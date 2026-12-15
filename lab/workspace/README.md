# LEVIS Workspace 0.1.3

**Windows research demonstrator** · [Download the verified ZIP](https://github.com/whitecatlord/LEVIS/raw/refs/heads/main/lab/workspace/LEVIS-WORKSPACE-0.1.3.zip) · [Browse the source](../../workspace/) · [Read the change log](../../workspace/CHANGES-0.1.3.txt)

Explore a reasoning trace, reconstruct a cube from its outer shells and compare different routes to the same mathematical result. The workspace runs on your computer at [127.0.0.1:8777](http://127.0.0.1:8777/).

## Start on Windows

1. Download the ZIP above and extract it completely. Keep the folder structure intact.
2. Open PowerShell in the extracted folder containing `server.py`. Run `py -0p` to list Python installations. Run `py -3.12 check_python.py` or substitute another installed interpreter.
3. Copy `pythons.cfg.example` to `pythons.cfg`. Enter the full path to each Python executable. One interpreter can fill both roles. Keep this file local.
4. Double-click **START-LEVIS-WORKSPACE.cmd**. Check the capability text beside **LIVE**. A room can use recorded results while another runs live.
5. Run **STOP-LEVIS-WORKSPACE.cmd** to verify process exit. The browser can report **UNCONFIRMED** when it loses contact. The launch window also prints the server exit code.

The launcher installs nothing. If you need a new environment, these PowerShell commands create one in the extracted folder. This optional setup requires internet access. The application bundles its fonts and 3D library for offline use.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install cryptography pydantic numpy "ortools==9.15.6755"
.\.venv\Scripts\python.exe check_python.py
(Resolve-Path .\.venv\Scripts\python.exe).Path
```

Use the printed path for both entries if the check confirms both roles. The single-environment recipe is optional. The Windows verification used separate environments.

| Role | Tested Python | Tested packages |
|---|---|---|
| Reasoning and LAB receipts | 3.12.10 | cryptography 50.0.0, pydantic 2.13.4 |
| Exact shell solver | 3.13.17 | NumPy 2.5.3, OR-Tools 9.15.6755 |

## Three things to try

| Room | Try this | Inspect |
|---|---|---|
| Reasoning loop | Enter `R(1)(1,2)` as Maths in the y-up frame. Add it and run live. | Select a step to see the input, operation, decision and cost. Some interpretations need clarification. |
| Shell growth | Grow an additive cube, keep two shells and rebuild. Then keep one shell of a general table and try the 2-second solver budget. | Compare forced, candidate and unresolved voxels. A timeout can leave feasibility undecided. |
| Pathways | Store a quarter turn, then three turns in the opposite direction. | Compare the equivalent transformations, distinct routes and LAB receipts. A recorded receipt cannot confirm a failed live check. |

## Verify the download

Run this in the directory containing the downloaded ZIP.

```powershell
Get-FileHash .\LEVIS-WORKSPACE-0.1.3.zip -Algorithm SHA256
```

Expected SHA-256

```text
86ac2a04af63704951357f37aabe7d82ae3fac53165a2f24186f3fead419a23b
```

The [source directory](../../workspace/) mirrors the archive contents. Its [manifest](../../workspace/MANIFEST-SHA256.txt) covers the application files. From that directory, run `selfcheck_app.py` with your configured server Python. See the [original instructions](../../workspace/README.txt) for details.

## Verification and limits

Windows verification passed 12/12 application checks, 108/108 shell checks and 7,970/7,970 pathway checks. The stop helper returned 0 for a confirmed clean exit, 2 for no responding app and 1 for a process that stayed alive. Exit codes 3 and 4 remain untested. Slow startup can produce conservative UNCONFIRMED messages. Model construction can exceed a solver budget. System-wide filesystem isolation has not been verified.

The display illustrates computation. These checks establish no speed advantage for geometric representations. The bundled prototype remains experimental. This package does not change the qualified foundation or the hosted demonstration.

See the repository's [licensing scope](../../LICENSES.md), [Three.js notice](../../workspace/site/vendor/three-LICENSE.txt) and [font licenses](../../workspace/site/fonts/). Existing terms remain in effect.
