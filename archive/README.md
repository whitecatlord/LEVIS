# Public inventory before consolidation

The snapshot covers six remote branch tips and six tags, including all 66 commits reachable from them. The baseline is main at `7c98abc`. The new integration branch and its tooling are outside that baseline. See the [component map](../docs/COMPONENTS.md) for the development path.

| Scope | Entries | Distinct SHA-256 values |
| --- | ---: | ---: |
| Baseline files | 173 | 172 |
| Baseline Python files | 41 | 41 |
| Git paths and versions across history | 626 | 494 |
| Python files across Git history | 242 | 178 |
| Python files including archive members | 843 | 356 |
| ZIPs including nested archives and release assets | 32 | 21 |

All seven uploaded release ZIPs matched their published digests. Reading 21 distinct archives checked 1,771 file members, once per distinct container. GitHub's automatically generated source downloads are represented by their Git trees. Local folders and private evidence were excluded.

## Finding a copy

- [refs.tsv](refs.tsv) maps each branch or tag to its full commit ID. [releases.tsv](releases.tsv) lists tag, asset name and GitHub digest.
- [catalog.tsv](catalog.tsv) lists each Git path once per blob version. Scope names every pinned tip containing that version. `history-only` means absent from all pinned tips. For the current application, replace the old `lab/workspace/source/` prefix with `workspace/`.
- For a ZIP member, search for its container digest in the SHA-256 column to find its parent. The catalog indexes only Python and ZIP members inside archives. Other members were read for CRC verification.
- Group by SHA-256 to locate copies. There are 44 repeated Python hashes across Git paths, but none among the 41 Python files on baseline main. The B0 and M1.1 repair trees both pin the same RC1 foundation ZIP (`0e14d41a…`). Removing either copy could break a manifest. A changed hash alone cannot identify a successor.

Keep historical distribution packages in releases. Preserve the existing Workspace download, bundled LAB, communication handoff and candidate foundation in place. Keep private material out of this catalog.

## Reproduce

Use a full Git clone with the pinned commits, Python 3 and GitHub CLI. Run from the repository root in Bash. The scanner reads archives in memory and never imports their code.

```bash
set -e
assets=$(mktemp -d)
while read -r tag name digest; do
  gh release download "$tag" --repo whitecatlord/LEVIS --pattern "$name" --dir "$assets"
done < archive/releases.tsv
python tools/catalog.py "$assets" --check
```

The script checks the pinned snapshot offline once the downloads are present. Omit `--check` only to regenerate the TSV. Review any new pins and release digests before refreshing the snapshot.
