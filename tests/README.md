# Reproducing the integration checks

Run from the repository root with Python 3.12. The first three commands use the standard library. The last command starts a temporary loopback server and requires the [Workspace dependencies](../lab/workspace/README.md#start-on-windows). Use a clean checkout and the configured server interpreter.

```text
python -B -m unittest discover -s tests
python -I -B lab/communication/codec.py
python -B engineering_lineage.py verify-ledger
cd workspace
python -B selfcheck_app.py
```

The Linux integration run passed all 12 communication checks and 12 Workspace checks with OR-Tools 9.15.6755. The unsigned engineering ledger was valid and empty. The distribution checks cover the pinned download, 43 mirrored files and the public manifest. [Catalog reproduction](../archive/README.md#reproduce) additionally needs the original release ZIPs.

For an intentional change, update the public checksums from a clean staged tree. Version any changed app separately so the published 0.1.3 archive remains reproducible. Keep machine-specific settings, temporary runs and private data outside the index.
