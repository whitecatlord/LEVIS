<p align="center"><img src="assets/recursive-squirrel-works.webp" width="100%" alt="Recursive Squirrel Works - Unique AI Solutions for Your World"></p>

# LEVIS Acorn 2 Beta

**[Download Acorn 2 for Windows x64 ↓](https://github.com/whitecatlord/LEVIS/releases/download/levis-acorn-2-beta-public/LEVIS-Acorn-2-Beta-Public-win-x64.zip)** &nbsp; · &nbsp; [Release notes](https://github.com/whitecatlord/LEVIS/releases/tag/levis-acorn-2-beta-public) &nbsp; · &nbsp; [SHA-256](https://github.com/whitecatlord/LEVIS/releases/download/levis-acorn-2-beta-public/LEVIS-Acorn-2-Beta-Public-win-x64.zip.sha256)

**Public learning demo** · Runs locally in a console · Python included · No language model required

Run a set of built-in number puzzles and watch it try to find a rule that fits. It starts with 11 supplied rules and a comparison toolkit. Across 24 exercises, it tries arithmetic expressions on 16 examples, then checks a matching candidate against 24 more. When it can’t find a match, it records `UNRESOLVED`.

## Start on Windows

1. **[Download the Windows ZIP](https://github.com/whitecatlord/LEVIS/releases/download/levis-acorn-2-beta-public/LEVIS-Acorn-2-Beta-Public-win-x64.zip).** Choose the file ending in `Public-win-x64.zip`. GitHub’s automatic source archives omit the bundled runtime.
2. Right-click the ZIP, choose **Extract All**, and pick a new folder you can write to. Open **Acorn-2-Public** inside it.
3. Double-click **`1-CHECK.cmd`**. Look for **PASS** with **24 visited, 21 matched, 3 unresolved**. Press a key to close the check. If it fails, stop and [report the error](https://github.com/whitecatlord/LEVIS/issues) without sharing your notebook or personal paths.
4. Double-click **`2-START.cmd`**. In the console, type **R** and press **Enter** to run a round. The check used a temporary notebook, so your first session starts fresh.

## Try a rewind

**First Rooms** introduces arithmetic patterns. In **Locked House**, matches unlock more exercises. **Mirror Garden** explores distances and transformations. After your first round, type **H** to see the attempts. Then type **W** and enter **5** to see which rules matched by the fifth attempt. Your later work stays intact.

| At the prompt | What happens |
| --- | --- |
| Enter alone | Try one exercise |
| R | Run 24 attempts |
| H | Show the history, including unresolved attempts |
| W | View results through an earlier attempt |
| Q | Quit and keep your progress |

Press **Enter** after each command. Acorn saves each attempt in `notebook.json` beside the launchers. Reopen **`2-START.cmd`** in the same folder to resume. Use one window per folder.

**How to read the result.** Three exercises change their outputs. Leaving them unresolved is expected. A match means an expression fit the sampled examples. The practice answers are visible in `practice.json`, so this demonstration cannot establish general learning. We tested the Windows package on one machine.

---

<details>
<summary><strong>Earlier release · Acorn Beta 1 — browser demo and download</strong></summary>

<p align="center"><img src="assets/acorn-beta.svg" width="100%" alt="LEVIS Acorn Beta — Watch a rule take shape. Rewind its history."></p>

<p align="center"><strong><a href="https://github.com/whitecatlord/LEVIS/releases/download/levis-acorn-beta-1/LEVIS-Acorn-Beta-1-win-x64.zip">Download Acorn Beta for Windows x64 ↓</a></strong> &nbsp; · &nbsp; <a href="https://github.com/whitecatlord/LEVIS/releases/tag/levis-acorn-beta-1">Release notes</a> &nbsp; · &nbsp; <a href="https://github.com/whitecatlord/LEVIS/releases/download/levis-acorn-beta-1/LEVIS-Acorn-Beta-1-win-x64.zip.sha256">SHA-256</a></p>

<p align="center">12.5 MB &nbsp; / &nbsp; Python included &nbsp; / &nbsp; Runs locally without a language model</p>

## What did the system know before it found the next rule?

LEVIS Acorn Beta explores that question in a simulated world. Watch it build rules from numerical examples, then rewind to the moment one rule began to depend on another. Each **plate** represents a rule. Lines connect it to the earlier rules it uses.

### Take your first look

1. **Extract** the entire [Windows ZIP](https://github.com/whitecatlord/LEVIS/releases/download/levis-acorn-beta-1/LEVIS-Acorn-Beta-1-win-x64.zip) into a fresh, writable folder. Use the named download above. GitHub’s automatic source archives omit the runtime.
2. **Check** the installation with `CHECK.cmd`. Expect 12 passes. Run `START-ACORN.cmd` and keep the browser tab active.
3. **Rewind** with **Acorn / Rewind** in the upper left. Select **Latest**, choose a plate that uses another plate, then step back with **Earlier**. When did the connection first appear? Return to that snapshot and try **Evaluate** with your own inputs.

Rewind preserves proposals, including ones that may be wrong. **Keep** separately saves a supported selection for rechecking. Close the tab and press **Ctrl+C** in the server window to stop. Keep your used folder private. Share only the original ZIP.

### What the beta demonstrates

| On one Windows 11 x64 PC | Observed result |
| --- | --- |
| Clean installation | All 12 packaged checks passed. |
| Two automatic cycles | Two different seeds produced 86 recorded snapshots in total. |
| Restart | The first snapshot returned 14 for input 7 before and after restart. |

**Optional guests.** With Ollama and the three models listed in [the release notes](https://github.com/whitecatlord/LEVIS/releases/tag/levis-acorn-beta-1), select **Connect local Ollama trio**. Guests receive the computed integer and are asked to repeat it. The app compares cleaned reply text exactly, so `7.0` differs from `7`. A mismatch cannot replace the decoded result. This tests faithful repetition. Whether the guests can catch a wrong calculation remains open.

**What you can inspect.** The ZIP includes readable browser and Python code. **Eight Core reasoning modules are compiled. Their source is not included.** The embedded Python distribution accounts for about 96% of the ZIP. No model weights are bundled. See `runtime/LICENSE`, `runtime/NOTICE` and `python/LICENSE.txt` for licensing.

> [!NOTE]
> This unsigned research beta has been tested on one machine. If you try it elsewhere, [report your Windows version, check count and first unexpected result](https://github.com/whitecatlord/LEVIS/issues). Please leave out private logs and memory files.

</details>

---

## Earlier experiment · Workspace 0.1.3

This separate Windows demo requires Python. Its setup and test counts below apply only to Workspace.

**Can two views of a growing cube tell you what’s hidden inside?** Try it on Windows, trace how LEVIS reaches a decision, and inspect the evidence for each step.

**[Download Workspace 0.1.3 for Windows (.zip)](https://github.com/whitecatlord/LEVIS/raw/refs/heads/main/lab/workspace/LEVIS-WORKSPACE-0.1.3.zip)** · [Setup and checksum](lab/workspace/README.md) · [Browse the Python and browser source](workspace/)

Windows · Python required for live computation · Runs locally · Experimental

**Developers** · [Component map and verification status](docs/COMPONENTS.md) · [Regression checks](tests/README.md) · [Branch and archive inventory](archive/README.md)

## Get started

1. Extract the entire ZIP. Follow the [Python setup guide](lab/workspace/README.md#start-on-windows) to configure the server and solver. You can use separate Python environments.
2. Double-click **START-LEVIS-WORKSPACE.cmd**. Your browser opens the local workspace. Check the text beside **LIVE** to see which rooms can run live.
3. Open **Shell growth** and try the experiment below. When you finish, run **STOP-LEVIS-WORKSPACE.cmd** to confirm process exit on Windows.

## First experiment · Same cube, different evidence

Choose **Additive growth rule** and click **Grow new**. Keep the same object for both steps.

| Keep | Try | What to look for |
| --- | --- | --- |
| **Keep the outer shell only** | **Show the 7 hidden interiors** | Seven different interiors can produce the same visible boundary under the additive rule. |
| **Keep two outer shells** | **Rebuild** | The link between successive shells reveals the growth rule. Check how many of the 3,375 hidden voxels the reconstruction verifies. |

The result depends on the rule. Try a general growth table and inspect what remains unresolved. A solver timeout can leave the question open.

### Explore the other rooms

- **Reasoning loop** — Select Maths and the y-up frame. Enter `R(1)(1,2)`, click **Add**, then **Run live**. Select a step to inspect its inputs, decision and cost.
- **Pathways** — Compare one quarter turn with three turns in the opposite direction. The routes reach the same destination. Each keeps its own sequence and verification receipt.

## What Windows verification covered

| Application checks | Shell checks | Pathway checks |
| ---: | ---: | ---: |
| 12 / 12 | 108 / 108 | 7,970 / 7,970 |

[Workspace 0.1.3 changes](workspace/CHANGES-0.1.3.txt) · [Verification limits](lab/workspace/README.md#verification-and-limits) · [Report a problem](https://github.com/whitecatlord/LEVIS/issues)

The browser reports **UNCONFIRMED** when it loses contact. The Windows stop helper checks whether the process exited. Slow startup can delay replies, and solver setup can exceed the selected budget. The checks cover this demonstrator. They establish no general speed advantage for geometric computation.

---

## LEVIS research and engineering

[Start building](#start-building) · [Project status](#what-exists-today) · [Architecture](#the-body-map) · [Contribute](docs/CONTRIBUTING.md) · [Discussions](https://github.com/whitecatlord/LEVIS/discussions)

<p align="center"><img src="assets/levis-banner.svg" alt="LEVIS — Build the body. Keep the lineage." width="100%"></p>

> [!IMPORTANT]
> **LEVIS Workbench security update** · [Fixes, verification and source download](SECURITY_HARDENING.md)

### A system that can carry its own engineering history

LEVIS explores how code, memory, evidence, relationships, and decisions can remain reconstructable as models, sessions, and components change. Its source handoff carries the skeleton, the reasons behind it, and explicit proposals for connecting the next parts.

The working rule is simple: **every new layer should preserve how it was built, what was tested, what failed, and who accepted its scope.** Contradictions and missing evidence stay visible.

This public snapshot contains recovered code, design memos, a 71-level engineering map, provenance records, and proposed bridges. Historical account chat excerpts are excluded from this public release.

### Earlier research · November 2026

[Compact communication and context-loss reconstruction](docs/COMMUNICATION_GEOMETRY_2026-11-01.md) tracks how information survives a transfer between sessions. The team reproduced 12 transport checks. [Inspect the code and public ZIP](lab/communication/README.md).

## Start building

```sh
git clone https://github.com/whitecatlord/LEVIS.git
cd LEVIS
python engineering_lineage.py status
```

Python 3.12+; the tracking and restoration helpers use the standard library.

1. Read [Build the Body](docs/BUILD_THE_BODY.txt).
2. Inspect [the engineering levels and gates](ENGINEERING_LEVELS.json).
3. Read [the final M1.1 structural review](docs/LEVIS_M1_1_FINAL_STRUCTURAL_REVIEW.md).
4. Choose a bounded gap and submit a bridge proposal using [the template](BRIDGE_PROPOSAL_TEMPLATE.json).
5. Preserve the pinned parent, add implementation evidence and negative controls, then request review.

## What exists today

| Layer | Present evidence | Next engineering step |
| --- | --- | --- |
| [Workspace 0.1.3](lab/workspace/README.md) | Windows demonstrator with live reasoning, shell reconstruction and route receipts | Review usability and reproduce the published checks |
| Bounded Base and fixed stock worker | Recorded scoped acceptance/adoption; preserved artifacts and limitations | Keep the exact inherited boundaries |
| Earlier desktop application | Local-model chat, restricted reference tools, ZIP intake and GUI-hosted draft jobs in inherited source | Extract durable work from the GUI process |
| Runtime M1.1 | Windows coordinator, authenticated local IPC, single-writer actor, lifecycle events and receipts | **Repair revision/history consistency and stored-receipt validation** |
| Modular M0 | In-process boundary and routing prototype | Execute acceptance controls, then implement the process ABI |
| Persistent runtime M1.2–M1.6 | Staged design and proposed connection points | Durable jobs → chat migration → GUI client → reference ownership → Windows qualification |
| Geometry and cross-model continuity | Recovered design and experimental directions | Build adapters and measure what survives reconstruction |

**M1.1 is HOLD_FOR_REPAIR.** Its supplied 64-test suite passed, but the final review found two additional ledger-content failures. A passing old suite does not close a newer failing control. This repository is a research/source handoff, with candidate status and evidence limits preserved.

## The body map

```mermaid
flowchart TD
    H[Human scope and authorization] --> C[Coordinator and typed controls]
    C --> J[Durable jobs and bounded inference]
    C --> M[Memory, events and receipts]
    C --> S[Supervisor, catalog and leases]
    S --> O[Replaceable capability modules]
    O --> E[Evidence and provenance]
    E --> G[Views, relations and reconstruction]
    G --> R[Review and explicit admission]
    R --> M
    M --> P[Next bounded bridge proposal]
    P --> H
```

The diagram is the **intended connection map**, not a claim that every connection is implemented. The September **modular M0–M11** plan and October **runtime M0.1/M1.0–M1.6** plan use separate namespaces.

## Lineage is part of the interface

- **Artifact ancestry:** exact file/package identities and parent relationships.
- **Mechanism rationale:** the defect or requirement a change addresses.
- **Engineering completion:** implementation, verification, review and acceptance tracked separately.
- **Runtime provenance:** scoped commands, receipts, source attribution and state transitions.
- **Bridge proposals:** explicit gaps, dependencies, target interfaces, tests and rollback.

```sh
python engineering_lineage.py propose-bridge --file BRIDGE_PROPOSAL_TEMPLATE.json
python engineering_lineage.py verify-ledger
```

Edit the proposal before recording it. A proposal grants no execution authority. The unsigned event chain records attributed assessments and detects inconsistency; it does not independently certify those assessments.

## Source layout

```text
workspace/        Workspace 0.1.3 application, engines and browser UI
lab/workspace/    Published Windows ZIP and startup guide
tests/            Packaging and integrity checks
tools/            Public history inventory generator
archive/          Public branch, module and release catalogs
lab/communication/  Compact communication experiments
candidates/       Preserved runtime M1.1 and separate modular M0 source
docs/             Architecture, reviews, public scope and contribution guide
lineage/          Public engineering index and artifact identities
assets/           Repository banner
ENGINEERING_LEVELS.json
engineering_lineage.py
restore_levis.py
llms.txt          Concise entry point for AI-assisted inspection
```

Download the public source ZIP or text transfer from [Releases](https://github.com/whitecatlord/LEVIS/releases). The public artifacts exclude historical chat exports. The private recovery master remains a separate local artifact.

## Help build the next layer

Useful contributions include reproducing the two M1.1 failures, proposing a narrowly scoped repair, strengthening negative controls, implementing the durable draft lane, and testing memory/provenance preservation across transformations. Cite the exact parent and show the evidence.

See [CONTRIBUTING](docs/CONTRIBUTING.md), [publication scope](docs/PUBLICATION_SCOPE.md), and [licensing scope](LICENSES.md). Candidate files retain their original license/provenance notices. The new handoff utilities and public presentation files have a separately scoped MIT license.

Public availability makes the project accessible to people and tools. Search-engine or third-party crawler inclusion is not guaranteed.
