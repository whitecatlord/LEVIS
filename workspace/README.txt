ANSWER-BEARING: NO.

LEVIS Workspace 0.1.3: the interactive demonstrator (finish-line item 4)
LAB. AUTHORITY_EFFECT: NONE. Isolated from the qualified 0.5.1 foundation.

WHAT IT IS
  One page with three rooms. A visitor watches LEVIS work through relationships instead of
  only reading its answers.
    Reasoning loop  inputs pass through shells S0 to S7 of prototype 0.6, to a guarded centre
    Shell growth    collapse an object to its outer shells, rebuild it, try to fool it
    Pathways        many routes to one place, kept apart and linked, never merged (W2)
  The same page runs in two modes:
    BROWSER  anywhere, including the shared web page. The maths runs in JavaScript ports that
             must match the Python byte for byte. Reasoning and LAB receipts are replayed from
             runs recorded with the real code.
    LIVE     this app, on this computer. The real Python runs behind the page: free-text
             reasoning, live frozen-LAB receipts for any route, and the exact solver M2
             (CP-SAT).

START
  Double-click START-LEVIS-WORKSPACE.cmd. It opens http://127.0.0.1:8777/ in your browser.
  STOP: run STOP-LEVIS-WORKSPACE.cmd. It asks the operating system whether the server process
  has exited and prints STOPPED with its exit code only if it has. The page's "Stop the app"
  button also stops the app, but a web page cannot see a process end. It reports only whether
  the app still answers, and says UNCONFIRMED when it no longer does; the launch window prints
  the real exit code. The app removes its _tmp folder when it exits. Ctrl+C also works, but
  Windows then asks "Terminate batch job (Y/N)?".
  PYTHON: the app installs nothing, and it can use two different Pythons.
    The server needs cryptography and pydantic (reasoning loop and W2, live).
    The exact solver M2 needs numpy and ortools 9.15, and runs in its own process.
  1  Run check_python.py with each Python on the computer ("py -0p" lists them). It prints
     which roles each one can fill.
  2  Copy pythons.cfg.example to pythons.cfg and enter the full path for "server=" and "m2=".
     One Python may fill both roles.
  A room whose Python is missing a package stays in browser mode; the launch window says
  which package.

ISOLATION
  - Binds to 127.0.0.1 only and refuses any Host header other than localhost.
  - No network calls; the page loads nothing from the internet (fonts and three.js are bundled).
  - Imports only its own copies under .\engine, listed with hashes in MANIFEST-SHA256.txt:
      prototype 0.6 (LAB code, not promoted)
      the pinned frozen LAB 81e05804...
      FROZEN 0.1 shell-growth scripts
  - Never imports the 0.5.1 foundation or LEVIS_LAB.
  - Temporary files go to .\_tmp inside this folder. Nothing else is written.

CHECK IT
  python selfcheck_app.py   (run it with the server Python; it reads pythons.cfg)
    1 every file matches the manifest
    2 no module is loaded from outside this folder or Python
    3 a foreign Host header is refused
    4 a live reasoning run reproduces the recorded fingerprint exactly
    5 a live W2 receipt reproduces the recorded receipt exactly; a six-move route gets one too
    6 M2 agrees with the golden M1 result on an additive object
    7 offline: no outside web address in the page or its scripts (fonts are bundled)
    8 a request that is not JSON is refused
    9 M2 with a 1-second budget returns a well-formed result even when it cannot decide
   10 the app stops on request with exit code 0 and removes _tmp
  In the page, each room's "Run self-check" button repeats the port conformance checks:
    shell growth: 108
    pathways:     7,970

WHAT IT DOES NOT CLAIM
  - No performance claims; timings are this computer's.
  - No LEVIS advantage.
  - The spheres picture the order of steps; they are not evidence that spherical geometry
    does the reasoning.
  - Turning or separating shells changes the view only.
  - Concepts marked CONCEPT compute nothing.
