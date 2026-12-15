#!/usr/bin/env python3
"""LEVIS Workspace 0.1: self-check of the Windows app. ANSWER-BEARING: NO.
Starts the app on a free local port (no browser), then checks:
  1 every file against MANIFEST-SHA256.txt
  2 /api/status: capabilities, and no module loaded from outside this folder or Python itself
  3 a foreign Host header is refused
  4 reasoning: a live run reproduces the recorded content fingerprint exactly (inputs M1 + C1)
  5 W2: a live LAB receipt reproduces the recorded receipt exactly (a quarter turn), and a
    six-move route gets a live receipt
  6 M2: the exact solver on a golden additive object forces all 3,375 inside voxels, with the
    same colours the golden M1 result gives
  7 offline: the page and its scripts name no outside web address (fonts are bundled)
  8 a request that is not JSON is refused
  9 M2 with a 1-second budget returns a well-formed result even when it cannot decide
 10 shutdown: the app stops on request with exit code 0 and removes its _tmp folder
 11 the stop helper (server.py --stop, used by STOP-LEVIS-WORKSPACE.cmd) reports STOPPED only after
    the operating system shows the process has exited, and says NOT STOPPED or unknown otherwise
  python selfcheck_app.py      (uses pythons.cfg, as the launcher does)
"""
import hashlib, json, re, socket, subprocess, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok or not detail else "  -- " + detail))


def call(port, path, body=None, host=None, timeout=200, ctype="application/json", extra=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": ctype, **({"Host": host} if host else {}), **(extra or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def main():
    bad = []
    for line in (HERE / "MANIFEST-SHA256.txt").read_text().splitlines():
        h, n = line.split("  ", 1)
        if hashlib.sha256((HERE / n).read_bytes()).hexdigest() != h:
            bad.append(n)
    check("1 manifest", not bad, ", ".join(bad[:5]))
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    server_py = sys.executable
    cfg = HERE / "pythons.cfg"
    if cfg.exists():
        for line in cfg.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("server=") and line.split("=", 1)[1].strip():
                server_py = line.split("=", 1)[1].strip().strip('"')
    print("   server Python:", server_py)
    srv = subprocess.Popen([server_py, "-B", str(HERE / "server.py"), "--port", str(port), "--no-browser"], cwd=str(HERE),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        for _ in range(60):
            try:
                code, st = call(port, "/api/status"); break
            except Exception:
                time.sleep(.5)
        caps = st["capabilities"]
        print("   capabilities:", caps)
        check("2 isolation: no foreign modules", not st["isolation"]["foreign_modules"], str(st["isolation"]["foreign_modules"][:3]))
        code, _ = call(port, "/api/status", host="example.com")
        check("3 foreign Host refused", code == 403, str(code))
        rec = json.loads((HERE / "site" / "recorded-reasoning.json").read_text())
        if caps["reasoning"] == "ok":
            menu = {m["id"]: m for m in rec["menu"]}
            obs = [{"id": i, "kind": menu[i]["kind"], "raw": menu[i]["raw"], "frame": menu[i]["frame"]} for i in ("M1", "C1")]
            code, r = call(port, "/api/reason", {"observations": obs})
            check("4 reasoning reproduces the recorded fingerprint", code == 200 and r["content_sha256"] == rec["runs"]["M1+C1"]["content_sha256"],
                  r.get("content_sha256", r.get("error", ""))[:16])
        else:
            check("4 reasoning (skipped: " + caps["reasoning"] + ")", False)
        w2rec = json.loads((HERE / "site" / "recorded-w2.json").read_text())
        if caps["w2"] == "ok":
            code, r = call(port, "/api/w2", {"keys": ["r+"]})
            check("5a W2 live receipt equals the recorded receipt", code == 200 and r["receipt_sha256"] == w2rec["routes"]["r+"]["receipt_sha256"])
            code, r = call(port, "/api/w2", {"keys": ["t>", "r+", "r+", "r+", "r+", "fd"]})
            check("5b W2 six-move route gets a verified live receipt", code == 200 and r["receipt"]["verdict"] == "verified")
        else:
            check("5 W2 (skipped: " + caps["w2"] + ")", False)
        golden = json.loads((HERE / "site" / "golden-shell.json").read_text())
        case = next(c for c in golden["cases"] if c["object"] == "additive-0" and c["condition"] == "D")
        if caps["m2"].startswith("ok"):
            code, r = call(port, "/api/m2", {"shells": case["shells"], "budget": 60})
            ok = code == 200 and r["backbone"] == "COMPLETE" and r["forced"] == 3375 and r["forced_coords"] == case["m1"]["forced_coords"] and r["forced_colours"] == case["m1"]["forced_colours"]
            check("6 M2 agrees with golden M1 on an additive object", ok, f"{r.get('verdict')} {r.get('forced')}")
        else:
            check("6 M2 (skipped: " + caps["m2"] + ")", False)
        own = [HERE / "site" / "index.html"] + [p for p in (HERE / "site").glob("*.js")]
        urls = sorted({u for p in own for u in re.findall(r"https?://[^\s\"'`<>)]+", p.read_text(encoding="utf-8"))})
        check("7 offline: no outside web address in the page or its scripts", not urls, ", ".join(urls[:4]))
        code, _ = call(port, "/api/m2", {"shells": case["shells"], "budget": 5}, ctype="text/plain")
        check("8 non-JSON request refused", code == 415, str(code))
        if caps["m2"].startswith("ok"):
            one = next(c for c in golden["cases"] if c["object"] == "table-0" and c["condition"] == "D")
            code, r = call(port, "/api/m2", {"shells": {"9": one["shells"]["9"]}, "budget": 1})
            check("9 M2 with a 1 s budget returns a well-formed result", code == 200 and r.get("verdict") in ("DETERMINED", "AMBIGUOUS", "CONTRADICTION", "UNDECIDED")
                  and r.get("backbone") in ("COMPLETE", "INCOMPLETE"), f"{code} {r.get('verdict')} {r.get('backbone')}")
            print(f"   (1 s budget gave {r.get('verdict')}, backbone {r.get('backbone')}, forced {r.get('forced')}, proven free {r.get('proven_free')})")
        code, _ = call(port, "/api/shutdown", {}, extra={"X-LEVIS-Stop": "yes"})
        try:
            rc = srv.wait(timeout=20)
        except subprocess.TimeoutExpired:
            rc = None
        check("10 clean shutdown: exit code 0 and _tmp removed", code == 200 and rc == 0 and not (HERE / "_tmp").exists(), f"http {code}, exit {rc}, _tmp exists {(HERE / '_tmp').exists()}")
    finally:
        if srv.poll() is None:
            srv.terminate()
            try:
                srv.wait(timeout=10)
            except subprocess.TimeoutExpired:
                srv.kill()
    # 11: the OS-confirmed stop helper
    s2 = socket.socket(); s2.bind(("127.0.0.1", 0)); port2 = s2.getsockname()[1]; s2.close()
    srv2 = subprocess.Popen([server_py, "-B", str(HERE / "server.py"), "--port", str(port2), "--no-browser"], cwd=str(HERE),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                call(port2, "/api/status"); break
            except Exception:
                time.sleep(.5)
        stop = subprocess.run([server_py, "-B", str(HERE / "server.py"), "--port", str(port2), "--stop"], cwd=str(HERE),
                              capture_output=True, text=True, timeout=60)
        rc = srv2.wait(timeout=20)
        again = subprocess.run([server_py, "-B", str(HERE / "server.py"), "--port", str(port2), "--stop"], cwd=str(HERE),
                               capture_output=True, text=True, timeout=60)
        check("11 stop helper: STOPPED only once the OS shows the exit; a second stop finds nothing",
              stop.returncode == 0 and "STOPPED" in stop.stdout and rc == 0 and again.returncode == 2,
              f"helper {stop.returncode} {stop.stdout.strip()[:120]} | server {rc} | second {again.returncode}")
        print("   " + stop.stdout.strip())
    finally:
        if srv2.poll() is None:
            srv2.terminate()
            srv2.wait(timeout=10)
    print(f"\n{sum(results)}/{len(results)} app checks passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
