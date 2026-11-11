"""Verify every packaged file against a Git commit without extracting the archive."""

import argparse
import hashlib
import json
import subprocess
import tarfile
from pathlib import Path, PurePosixPath


def verify(repo, archive, revision="HEAD"):
    def git(*args):
        return subprocess.check_output(
            ["git", "-c", f"safe.directory={repo.as_posix()}", *args], cwd=repo
        )

    commit = git("rev-parse", revision).decode().strip()
    files = {}
    with tarfile.open(archive, "r:gz") as package:
        for member in package.getmembers():
            if not member.isfile():
                raise ValueError(f"unexpected archive entry: {member.name}")
            name = PurePosixPath(member.name)
            if name.parts[0] != "package" or ".." in name.parts:
                raise ValueError(f"unsafe archive path: {member.name}")
            relative = name.relative_to("package").as_posix()
            if relative in files:
                raise ValueError(f"duplicate archive path: {relative}")
            data = package.extractfile(member).read()
            committed = git("show", f"{commit}:{relative}")
            if data != committed:
                raise ValueError(f"package differs from Git commit: {relative}")
            files[relative] = hashlib.sha256(data).hexdigest()
    return {
        "commit": commit,
        "archive": archive.name,
        "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "file_count": len(files),
        "source_matches_commit": True,
        "files": files,
        "scope": "Package source provenance only; not real research acceptance.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = verify(args.repo.resolve(), args.archive.resolve(), args.revision)
    serialized = json.dumps(result, indent=2) + "\n"
    if args.out:
        args.out.write_text(serialized, encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "files"}))
