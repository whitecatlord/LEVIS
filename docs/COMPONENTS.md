# Where to work on LEVIS

Start with [Workspace 0.1.3](../workspace/). Run the [setup guide](../lab/workspace/README.md) before changing code. The source matches the published Windows ZIP. The [checks](../tests/README.md) enforce that identity for this snapshot.

| Task | Source | What the evidence supports |
| --- | --- | --- |
| Run the desktop demo | [Server](../workspace/server.py), [browser](../workspace/site/), [stop helper](../workspace/STOP-LEVIS-WORKSPACE.cmd) | [Windows verification](../lab/workspace/README.md#verification-and-limits) covers the demonstrator. Exit codes 3 and 4 and system-wide filesystem isolation remain unverified. Slow starts may show UNCONFIRMED. |
| Trace a reasoning step | [Prototype and W2](../workspace/engine/lab06/levis-prototype-0.6/) | 0.6 is experimental. Keep the bundled frozen LAB reference alongside the bridge. The separately qualified 0.5.1 foundation retains its scope. |
| Reconstruct an interior | [Frozen geometry modules](../workspace/engine/frozen/) and [solver worker](../workspace/m2_worker.py) | M1 handles algebra, M2 uses CP-SAT and M3 checks gauge variants. Solver budgets can overrun. An incomplete search leaves uncertainty. No speed advantage established. |
| Read the Architect One tests | [Results](../lab/architect-one/README.md) and [scripts](../lab/architect-one/tests/) | Simulated worlds, one builder, no independent review. The engine is unpublished, so the scripts can't be run from this repository. |
| Test evidence transport | [Communication lab](../lab/communication/) | Standalone codec and tests. A successful round trip preserves the input's authority level. |

Keep the engines inside the package. Its loader, manifests and ZIP use these paths. A separate top-level core or persistent runtime would imply a tested integration that this snapshot does not contain.

## Other development lines

The links below identify the reviewed snapshots. Test totals in this section come from their records. They were not replayed in this consolidation.

| Snapshot | Disposition |
| --- | --- |
| [M1.1 repair and modular M0](../candidates/) | Historical handoff. M1.1 remains HOLD_FOR_REPAIR for history and receipt issues despite 64 passing tests. Preserve its nested foundation archive. |
| [Windows checkpoint](https://github.com/whitecatlord/LEVIS/blob/0ba4dea34939b69198ef1e1e036d5f2dc2b0de1a/docs/WINDOWS_CHECKPOINT_2026-11-02.md) | Later B0 and B5 candidates, 236 tests recorded. Separate acceptance remains open. |
| [M1.2 drafts](https://github.com/whitecatlord/LEVIS/tree/ffe33e17f500f6eb20c94be8eb0f7ccea04e9744/candidates/runtime-m1.2-drafts) | Durable draft candidate, 78 passed and one skipped. |
| [Qt workbench](https://github.com/whitecatlord/LEVIS/tree/c1e5570d1203c74902df4182268647e757524b9b/candidates/qt-workbench) | [Operator acceptance](https://github.com/whitecatlord/LEVIS/blob/c2c3bf7d234dc7d1821c50bbe746d77925e7e639/candidates/body-assembly/OPERATOR_ACCEPTANCE.json) covers the demonstrated 14-test scope only. |
| [Body assembly](https://github.com/whitecatlord/LEVIS/tree/c2c3bf7d234dc7d1821c50bbe746d77925e7e639/candidates/body-assembly) | Descends from all three preceding branch tips. Use this snapshot for assembled prototype research. The 101-test candidate has its own disposition. |
| [Workbench hardening](../SECURITY_HARDENING.md) | Separate release asset, 71 Python and 26 frontend checks recorded. Independent review open. Check these changes before reusing older workbench code. |
| [Language review](https://github.com/whitecatlord/LEVIS/tree/e5e22d548ad682235fd88ca0461bcb24fe08c022/lab/language_review_20261202) | Parallel research candidate. Its diagnostics apply to their named snapshots. |

[Full commit IDs and checksums](../archive/) allow comparisons without merging branches. Keep historical candidate manifests and private custody records in their original locations. No license changes are implied by this layout.
