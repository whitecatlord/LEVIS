"""Inventory pinned public history and release assets without extracting archives."""
import argparse
import csv
import hashlib
import io
import subprocess
import zipfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "archive"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def records(name):
    with (ARCHIVE / name).open(encoding="utf8", newline="") as stream:
        return list(csv.reader(stream, delimiter="\t"))


def inventory(releases):
    refs = defaultdict(list)
    for name, commit in records("refs.tsv"):
        refs[commit].append(name)
    commits = git("rev-list", *refs).decode().splitlines()
    paths = defaultdict(list)
    for commit in commits:
        for entry in git("ls-tree", "-rz", commit).split(b"\0"):
            if entry:
                meta, path = entry.decode().split("\t", 1)
                paths[path, meta.split()[2]].extend(refs.get(commit, []))

    rows, blobs, archives = [], {}, {}

    def visit(data, path, container, scope, depth=0):
        sha = digest(data)
        rows.append((path, sha, len(data), container, scope))
        if path.lower().endswith(".zip") and sha not in archives:
            if depth > 12:
                raise ValueError("Excessive nesting")
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                files = [f for f in z.infolist() if not f.is_dir()]
                archives[sha] = len(files)
                for f in files:
                    if f.file_size > 256 * 1024**2:
                        raise ValueError(f.filename)
                    contents = z.read(f)
                    if f.filename.lower().endswith((".py", ".pyw", ".zip")):
                        visit(contents, f.filename, sha, "member", depth + 1)

    for (path, blob), names in paths.items():
        if blob not in blobs:
            blobs[blob] = git("cat-file", "blob", blob)
        visit(blobs[blob], path, "git", ",".join(sorted(names)) or "history-only")
    for tag, name, expected in records("releases.tsv"):
        data = (releases / name).read_bytes()
        if "sha256:" + digest(data) != expected:
            raise ValueError("Release digest mismatch " + name)
        visit(data, name, "release", tag)
    print(len(commits), "commits,", len(archives), "distinct archives,", sum(archives.values()), "members")
    return sorted(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("releases", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter="\t", lineterminator="\n")
    writer.writerow(["path", "sha256", "bytes", "container", "scope"])
    writer.writerows(inventory(args.releases))
    target = ARCHIVE / "catalog.tsv"
    data = buf.getvalue().encode()
    if args.check:
        if target.read_bytes() != data:
            raise SystemExit("Inventory differs")
    else:
        target.write_bytes(data)


if __name__ == "__main__":
    main()
