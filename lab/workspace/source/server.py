#!/usr/bin/env python3
"""LEVIS Workspace 0.1: the Windows app. LAB; AUTHORITY_EFFECT: NONE.

Serves the same workspace page as the web version, and runs the REAL code behind it:
  /api/reason   integrated prototype 0.6 (LAB code, not promoted) with the pinned frozen LAB,
                a fresh instance per run, any text you type
  /api/w2       W2 (prototype 0.6) on any route of up to six moves, with a live frozen-LAB receipt
  /api/m2       the exact solver M2 (CP-SAT, FROZEN 0.1 sg_m2.py), one fresh process per run

Isolation:
  - binds to 127.0.0.1 only and accepts only a localhost Host header;
  - makes no network calls (the prototype's optional model adapter is never used);
  - imports only its own copies in ./engine. It never imports the qualified 0.5.1 foundation
    or anything under LEVIS_LAB;
  - temporary files go to ./_tmp, inside this folder, and nothing else is written;
  - nothing it computes is admitted anywhere.
It installs nothing. If a package is missing, /api/status says which, and that room stays in
browser mode.

Two Pythons are allowed (0.1.1, finding F-3). The Python that runs this server needs
cryptography and pydantic (reasoning and W2). M2 runs in its own process, under the Python
named in pythons.cfg ("m2=...") or in LEVIS_M2_PYTHON, which needs numpy and ortools.
Stopping (0.1.1, F-4): the page's "Stop the app" button or STOP-LEVIS-WORKSPACE.cmd ends the
server cleanly with exit code 0 and removes the _tmp folder. Ctrl+C also cleans up.

  python server.py [--port 8777] [--no-browser]
"""
import argparse
import hashlib
import secrets
import shutil
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP = "LEVIS-WORKSPACE-0.1.3"
HERE = Path(__file__).resolve().parent
SITE = HERE / "site"
PROTO = HERE / "engine" / "lab06" / "levis-prototype-0.6"
FROZEN = HERE / "engine" / "frozen"
TMP = HERE / "_tmp"
sys.path.insert(0, str(PROTO))
MAX_BODY = 64 * 1024
LOCK_REASON, LOCK_W2, LOCK_M2 = threading.Lock(), threading.Lock(), threading.Lock()
CAP, MOD = {}, {}
HTTPD = None
INSTANCE = secrets.token_hex(8)  # identifies this run of the server; a restart gets a new one


class ProcessWatch:
    """Asks the operating system whether a process has exited. It never signals or ends it.
    On Windows it opens a query/synchronize handle BEFORE the stop request, so the exit code can
    be read afterwards and the process id cannot be confused with a reused one."""

    def __init__(self, pid):
        self.pid, self.handle = pid, None
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            self.k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            self.k32.OpenProcess.restype = wintypes.HANDLE
            self.k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            self.k32.WaitForSingleObject.restype = wintypes.DWORD
            self.k32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
            self.k32.GetExitCodeProcess.restype = wintypes.BOOL
            self.k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
            self.k32.CloseHandle.argtypes = (wintypes.HANDLE,)
            self.wintypes, self.ctypes = wintypes, ctypes
            self.handle = self.k32.OpenProcess(0x00100000 | 0x1000, False, pid)  # SYNCHRONIZE | QUERY_LIMITED_INFORMATION

    def close(self):
        if os.name == "nt" and self.handle:
            self.k32.CloseHandle(self.handle)
        self.handle = None

    def wait(self, seconds):
        """(exited, exit_code or None). exited is True only if the OS reports the process gone."""
        deadline = time.monotonic() + seconds
        if os.name == "nt":
            if not self.handle:
                return None, None  # could not observe it at all
            try:
                left = max(0, int((deadline - time.monotonic()) * 1000))
                w = self.k32.WaitForSingleObject(self.handle, left)
                if w == 0x102:  # WAIT_TIMEOUT: still running
                    return False, None
                if w != 0:  # WAIT_FAILED or anything unexpected: not observed
                    return None, None
                code = self.wintypes.DWORD()
                ok = self.k32.GetExitCodeProcess(self.handle, self.ctypes.byref(code))
                return True, (code.value if ok else None)
            finally:
                self.close()
        while time.monotonic() < deadline:
            try:
                os.kill(self.pid, 0)  # POSIX signal 0: an existence check only; it sends nothing
                stat = Path(f"/proc/{self.pid}/stat")
                if stat.exists() and stat.read_text().split(")")[-1].split()[0] == "Z":
                    return True, None  # exited, not yet collected by its parent
            except ProcessLookupError:
                return True, None
            except PermissionError:
                pass  # it exists
            time.sleep(.2)
        return False, None


def configured_python(name, env):
    if os.environ.get(env):
        return os.environ[env]
    cfg = HERE / "pythons.cfg"
    if cfg.exists():
        for line in cfg.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if k.strip() == name and v.strip():
                    return v.strip().strip('"')
    return sys.executable


M2_PYTHON = configured_python("m2", "LEVIS_M2_PYTHON")


def sha_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def canon(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def probe():
    try:
        import prototype  # noqa: F401
        import pydantic  # noqa: F401  (the frozen LAB needs it in its own process)
        MOD["prototype"] = prototype
        CAP["reasoning"] = "ok"
    except Exception as e:  # report, do not install
        CAP["reasoning"] = f"unavailable: {type(e).__name__}: {e}"
    try:
        import w2  # noqa: F401
        MOD["w2"] = w2
        CAP["w2"] = "ok" if CAP["reasoning"] == "ok" else CAP["reasoning"]
    except Exception as e:
        CAP["w2"] = f"unavailable: {type(e).__name__}: {e}"
    try:  # M2 runs under its own Python, possibly a different one (F-3): probe that one
        p = subprocess.run([M2_PYTHON, "-c", "import numpy, ortools; print(ortools.__version__, numpy.__version__)"],
                           capture_output=True, text=True, timeout=120)
        if p.returncode == 0:
            ov, nv = p.stdout.split()
            CAP["m2"] = f"ok (OR-Tools {ov}, numpy {nv}; {M2_PYTHON})"
        else:
            CAP["m2"] = f"unavailable under {M2_PYTHON}: {p.stderr.strip().splitlines()[-1] if p.stderr.strip() else 'import failed'}"
    except Exception as e:
        CAP["m2"] = f"unavailable under {M2_PYTHON}: {type(e).__name__}: {e}"


def isolation_report():
    import sysconfig
    paths = sysconfig.get_paths()
    roots = {str(Path(r).resolve()) for r in [HERE, sys.prefix, sys.base_prefix, sys.exec_prefix,
                                              paths["stdlib"], paths["platstdlib"], paths["purelib"], paths["platlib"]]}
    bad = []
    for name, m in list(sys.modules.items()):
        f = getattr(m, "__file__", None)
        if not f:
            continue
        rf, af = str(Path(f).resolve()), os.path.abspath(f)  # a stdlib file may be a link to elsewhere (e.g. /etc)
        if any(x in p for x in ("LEVIS_LAB", "levis_packet") for p in (rf, af)):
            bad.append(f"{name}: {f}")
        elif not any(p.startswith(r) for p in (rf, af) for r in roots) and not any(x in af for x in ("site-packages", "dist-packages")):
            bad.append(f"{name}: {f}")
    return {"foreign_modules": bad, "temp_dir": str(TMP), "bind": "127.0.0.1"}


# ---------------------------------------------------------------- reasoning ----

def subvalues(v):
    yield v
    if isinstance(v, dict):
        for x in v.values():
            yield from subvalues(x)
    elif isinstance(v, list):
        for x in v:
            yield from subvalues(x)


def preview(v, n=500):
    s = canon(v)
    return s if len(s) <= n else s[: n - 1] + "…"


def reason(observations):
    P = MOD["prototype"]
    obs = tuple(P.Observation(o.get("id") or f"U{i + 1}", o["kind"], o["raw"], o["frame"]) for i, o in enumerate(observations))
    t0 = time.perf_counter()
    r = P.Prototype().run(obs)
    wall = time.perf_counter() - t0
    stripped = dict(r, trace=[{k: v for k, v in e.items() if k != "elapsed_ns"} for e in r["trace"]])
    outs = [canon(e["output"]) for e in r["trace"]]
    ins = [canon(e["input"]) for e in r["trace"]]
    parts = [[p for p in sorted({canon(v) for v in subvalues(e["output"])} - {"true", "false", "null"}, key=len) if len(p) >= 10]
             for e in r["trace"]]
    trace = [[P.SHELLS.index(e["shell"]), e["rule"], e["reason"], e["input_bytes"], e["output_bytes"], e["elapsed_ns"],
              preview(e["output"]), preview(e["input"]), [i for i in range(j) if any(p in ins[j] for p in parts[i])], None]
             for j, e in enumerate(r["trace"])]
    return {"content_sha256": hashlib.sha256(canon(stripped).encode()).hexdigest(), "center": r["center"],
            "captured": r["captured"], "language": r["language"], "inspections": len(r["inspections"]),
            "memory_count": r["memory_count"], "isolated_detail": r["inspections"], "trace": trace,
            "wall_seconds": round(wall, 4), "live": True}


# ----------------------------------------------------------------------- W2 ----

STEP = {"r+": {"op": "rot", "k": 1}, "r-": {"op": "rot", "k": -1}, "fx": {"op": "reflect", "axis": "x"},
        "fy": {"op": "reflect", "axis": "y"}, "fd": {"op": "reflect", "axis": "diag"},
        "fa": {"op": "reflect", "axis": "antidiag"}, "t>": {"op": "translate", "dx": 1, "dy": 0},
        "t^": {"op": "translate", "dx": 0, "dy": 1}, "t<": {"op": "translate", "dx": -1, "dy": 0},
        "tv": {"op": "translate", "dx": 0, "dy": -1}}
_W2_VERIFIER = None


def w2_route(keys):
    global _W2_VERIFIER
    P, W = MOD["prototype"], MOD["w2"]
    if _W2_VERIFIER is None:
        _W2_VERIFIER = P.WarmVerifier()
    steps = [STEP[k] for k in keys]
    term = steps[0] if len(steps) == 1 else {"op": "compose", "steps": steps}
    cid = "R-" + "".join(keys)  # the recording's naming, so receipts for routes of up to three moves match it
    case = {"id": cid, "object": "L", "corners": W.CORNERS, "frame": "y-up", "term": term}
    t0 = time.perf_counter()
    answers, store, details = W.run_all_detailed(_W2_VERIFIER, {cid: case})
    wall = time.perf_counter() - t0
    rec = store.records()[0] if store.records() else None
    rc = details[cid]["receipts"][0] if details[cid]["receipts"] else None
    return {"map": rec["map"] if rec else None, "class_id": rec["class_id"] if rec else None,
            "equivalent_to_target": rec["equivalent_to_target"] if rec else None,
            "receipt": rc, "receipt_sha256": hashlib.sha256(canon(rc).encode()).hexdigest() if rc else None,
            "wall_seconds": round(wall, 4), "live": True}


# ----------------------------------------------------------------------- M2 ----

def m2(shells, budget):
    t0 = time.perf_counter()
    p = subprocess.run([M2_PYTHON, "-B", str(HERE / "m2_worker.py")], input=json.dumps({"shells": shells, "budget": budget}),
                       capture_output=True, text=True, timeout=budget + 30, cwd=str(HERE))
    if p.returncode != 0:
        raise RuntimeError(p.stderr[-800:])
    out = json.loads(p.stdout)
    out["process_seconds"] = round(time.perf_counter() - t0, 4)
    out["live"] = True
    return out


# ------------------------------------------------------------------- server ----

TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".json": "application/json",
         ".txt": "text/plain; charset=utf-8", ".css": "text/css; charset=utf-8"}


class Handler(BaseHTTPRequestHandler):
    server_version = APP

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

    def _host_ok(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, '{"error":"localhost only"}')
        path = self.path.split("?")[0].split("#")[0]
        if path == "/api/status":
            body = {"live": True, "app": APP, "instance": INSTANCE, "pid": os.getpid(), "python": sys.version.split()[0], "capabilities": CAP,
                    "isolation": isolation_report(),
                    "provenance": {**{n: sha_file(PROTO / n) for n in ("prototype.py", "w2.py", "workspace.py", "reference_bridge.py")},
                                   **{n: sha_file(FROZEN / n) for n in ("seedops.py", "sg_m1.py", "sg_m2.py")},
                                   "LEVIS-Frozen-LAB-Reference.zip": sha_file(PROTO.parent / "LEVIS-Frozen-LAB-Reference.zip")}}
            return self._send(200, canon(body))
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (SITE / rel).resolve()
        if not str(target).startswith(str(SITE.resolve())) or not target.is_file():
            return self._send(404, "not found", "text/plain")
        return self._send(200, target.read_bytes(), TYPES.get(target.suffix, "application/octet-stream"))

    def do_POST(self):
        if not self._host_ok():
            return self._send(403, '{"error":"localhost only"}')
        if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
            # a JSON content type forces a browser preflight, which this server never grants to other sites
            return self._send(415, '{"error":"application/json required"}')
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            return self._send(413, '{"error":"request too large"}')
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
            if self.path == "/api/shutdown":
                if self.headers.get("X-LEVIS-Stop") != "yes":
                    return self._send(400, '{"error":"missing X-LEVIS-Stop header"}')
                self._send(200, '{"stopping":true}')
                threading.Thread(target=HTTPD.shutdown, daemon=True).start()
                return None
            if self.path == "/api/reason":
                obs = body.get("observations") or []
                if not (1 <= len(obs) <= 3) or any(o.get("kind") not in ("language", "math", "code", "clarification")
                                                   or o.get("frame") not in ("y-up", "y-down", "none")
                                                   or not isinstance(o.get("raw"), str) or len(o["raw"]) > 256
                                                   or (o.get("id") is not None and not (isinstance(o["id"], str) and len(o["id"]) == 2
                                                       and o["id"][0].isupper() and o["id"][1].isdigit())) for o in obs):
                    return self._send(400, '{"error":"one to three observations: kind, frame and text up to 256 characters"}')
                if CAP.get("reasoning") != "ok":
                    return self._send(503, canon({"error": CAP.get("reasoning")}))
                with LOCK_REASON:
                    return self._send(200, canon(reason(obs)))
            if self.path == "/api/w2":
                keys = body.get("keys") or []
                if not (1 <= len(keys) <= 6) or any(k not in STEP for k in keys):
                    return self._send(400, '{"error":"one to six known moves"}')
                if CAP.get("w2") != "ok":
                    return self._send(503, canon({"error": CAP.get("w2")}))
                with LOCK_W2:
                    return self._send(200, canon(w2_route(keys)))
            if self.path == "/api/m2":
                shells, budget = body.get("shells") or {}, float(body.get("budget") or 20)
                if not shells or any(k not in ("8", "9") for k in shells) or not (1 <= budget <= 150):
                    return self._send(400, '{"error":"shells 8 and/or 9 as hex, budget 1 to 150 seconds"}')
                if not CAP.get("m2", "").startswith("ok"):
                    return self._send(503, canon({"error": CAP.get("m2")}))
                if not LOCK_M2.acquire(blocking=False):
                    return self._send(409, '{"error":"an M2 run is already in progress"}')
                try:
                    return self._send(200, canon(m2(shells, budget)))
                finally:
                    LOCK_M2.release()
            return self._send(404, '{"error":"unknown endpoint"}')
        except Exception as e:
            return self._send(500, canon({"error": f"{type(e).__name__}: {e}"}))


def stop_running(port):
    """Stop the app on this port and report ONLY what the operating system confirms (F-5).
    Exit code 0 means the server process was seen to exit. Anything else is reported as not stopped
    or unconfirmed."""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=10) as r:
            st = json.loads(r.read())
        pid, inst = int(st["pid"]), st["instance"]
    except Exception as e:
        print(f"No LEVIS Workspace answered on port {port} ({e}). Nothing was stopped; its state is unknown.")
        return 2
    watch = ProcessWatch(pid)
    # With the watch in place, confirm the same app still holds that pid. A live process's pid cannot
    # be reused, so this ties the watch to the server and not to some other process.
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=10) as r:
            again = json.loads(r.read())
        same = again.get("instance") == inst and int(again.get("pid", -1)) == pid
    except Exception:
        same = False
    if not same:
        watch.close()
        print(f"UNCONFIRMED: the app on port {port} changed or stopped answering before the stop was sent. "
              "Nothing was sent; its state is unknown.")
        return 4
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/shutdown", data=b"{}",
                                 headers={"Content-Type": "application/json", "X-LEVIS-Stop": "yes"})
    try:
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as e:
        print(f"The stop request did not complete ({e}). Checking the process anyway.")
    exited, code = watch.wait(20)
    if exited:
        print(f"STOPPED: the operating system reports that server process {pid} (instance {inst}) has exited"
              + (f" with exit code {code}." if code is not None else "."))
        return 0 if code in (0, None) else 3
    if exited is None:
        print(f"UNCONFIRMED: could not observe process {pid}. The launch window shows the real exit code.")
        return 4
    print(f"NOT STOPPED: server process {pid} is still running after 20 seconds.")
    return 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8777)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--stop", action="store_true", help="ask the running app on --port to stop cleanly")
    a = ap.parse_args()
    if a.stop:
        return stop_running(a.port)
    TMP.mkdir(exist_ok=True)
    tempfile.tempdir = str(TMP)
    for var in ("TMP", "TEMP", "TMPDIR"):
        os.environ[var] = str(TMP)
    probe()
    print(f"{APP}: http://127.0.0.1:{a.port}/   (Ctrl+C to stop)")
    for k, v in CAP.items():
        print(f"  {k:10s} {v}")
    global HTTPD
    httpd = HTTPD = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    if not a.no_browser:
        threading.Timer(.8, lambda: webbrowser.open(f"http://127.0.0.1:{a.port}/")).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        if _W2_VERIFIER is not None:
            _W2_VERIFIER.close()
        shutil.rmtree(TMP, ignore_errors=True)  # only this app's own temporary folder
        print(f"{APP} stopped cleanly.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
