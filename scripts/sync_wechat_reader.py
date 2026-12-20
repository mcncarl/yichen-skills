"""Verify the packaged reader offline. Update only from a reviewed local Git commit.

python3 scripts/sync_wechat_reader.py --source ../yichen-wechat-reader --update
python3 scripts/sync_wechat_reader.py
python3 scripts/sync_wechat_reader.py --source ../yichen-wechat-reader
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
READER = ROOT / "yichen-wechat-reader"
LOCK = ROOT / "scripts/reader.lock.json"
REPO = "mcncarl/yichen-wechat-reader"
FILES = (
    "LICENSE", "README.en.md", "README.md", "SKILL.md", "THIRD_PARTY_NOTICES.md",
    "agents/openai.yaml", "scripts/_article.py", "scripts/read.py",
    "tests/test_parser.py", "tests/test_reader.py",
)


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def manifest(commit, files):
    return {"repository": REPO, "commit": commit,
            "sha256": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Local checkout of " + REPO)
    parser.add_argument("--update", action="store_true", help="Import HEAD from --source")
    args = parser.parse_args()
    if args.update and not args.source:
        parser.error("--update requires --source")
    if args.update:
        commit = git(args.source, "rev-parse", "HEAD").decode().strip()
    else:
        lock = json.loads(LOCK.read_text(encoding="utf-8"))
        commit = lock["commit"]
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise SystemExit("Invalid reader commit")
    for name in FILES:
        dest = READER / name
        if dest.resolve() != dest:
            raise SystemExit("Unexpected symlink in reader package: " + name)
    if args.source:
        source = {name: git(args.source, "show", commit + ":" + name) for name in FILES}
        if source["LICENSE"] != (ROOT / "LICENSE").read_bytes():
            raise SystemExit("Reader license changed. Review before updating.")
        if args.update:
            lock = manifest(commit, source)
            for name, data in source.items():
                dest = READER / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
            LOCK.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
        elif lock != manifest(commit, source):
            raise SystemExit("Reader lock differs from source commit " + commit)
    package = {name: (READER / name).read_bytes() for name in FILES}
    if manifest(commit, package) != lock:
        raise SystemExit("Reader mismatch. Update from the reviewed standalone repository.")
    if (ROOT / ".git").exists():
        tracked = set(git(READER, "ls-files", "-z", ".").decode().split("\0")) - {""}
        if tracked - set(FILES):
            raise SystemExit("Unexpected files in reader package: " + repr(tracked - set(FILES)))
    print(f"Verified {len(FILES)} files from {REPO}@{commit}")


if __name__ == "__main__":
    main()
