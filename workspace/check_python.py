#!/usr/bin/env python3
"""LEVIS Workspace: which rooms can THIS Python run? Read-only; installs nothing.
Run it with each Python on the computer, for example:  py -0p  lists them, then
  C:\\path\\to\\python.exe check_python.py
Then put the right paths in pythons.cfg (see pythons.cfg.example)."""
import importlib
import sys

print("Python", sys.version.split()[0], "at", sys.executable)
found = {}
for name in ("cryptography", "pydantic", "numpy", "ortools"):
    try:
        m = importlib.import_module(name)
        found[name] = getattr(m, "__version__", "present")
    except Exception as e:
        found[name] = None
    print(f"  {name:13s} {found[name] or 'missing'}")
server_ok = bool(found["cryptography"] and found["pydantic"])
m2_ok = bool(found["numpy"] and found["ortools"])
print("Can run the server (reasoning and W2 live):", "yes" if server_ok else "no")
print("Can run the exact solver M2:", "yes" if m2_ok else "no")
if m2_ok and not str(found["ortools"]).startswith("9.15"):
    print("  note: the experiment used OR-Tools 9.15; this one is", found["ortools"])
