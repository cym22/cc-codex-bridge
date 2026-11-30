#!/usr/bin/env python3
"""Write a receipt for the named Claude window."""
import argparse
from datetime import datetime, timezone
import fcntl
import os
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
from bridge_store import locked_log, receipt_name, receipt_path, record


def publish(path, entry, append):
    folder = path.parent
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Serialise read-modify-rename for concurrent writers, including appends.
    directory = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        if path.is_symlink():
            raise ValueError("unexpected link at receipt path")
        if path.exists():
            if not append:
                raise ValueError(f"receipt already exists: {path}")
            entry = path.read_text(encoding="utf-8") + "\n---\n\n" + entry
        with tempfile.NamedTemporaryFile(dir=folder, prefix=".reply-", mode="w",
                                         encoding="utf-8", delete=False) as tmp:
            staged = Path(tmp.name)
            try:
                tmp.write(entry)
                tmp.flush()
                os.fsync(tmp.fileno())
                os.replace(staged, path)
            finally:
                staged.unlink(missing_ok=True)
    finally:
        os.close(directory)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=receipt_name)
    parser.add_argument("--task", required=True, type=receipt_name)
    parser.add_argument("--from", dest="sender", type=receipt_name)
    parser.add_argument("--file", type=Path, help="read the body from a UTF-8 file")
    parser.add_argument("--append", action="store_true")
    parser.add_argument("text", nargs="*")
    args = parser.parse_intermixed_args(argv)
    if bool(args.file) == bool(args.text):
        parser.error("supply message text or --file")
    os.umask(0o077)
    body = args.file.read_text(encoding="utf-8") if args.file else " ".join(args.text)
    if not body.strip():
        parser.error("empty receipt")
    path = receipt_path(args.target, args.task)
    header = [f"# 任务号 {args.task}"]
    if args.sender:
        header.append(f"发件 Codex：{args.sender}")
    header.append("时间：" + datetime.now(timezone.utc).isoformat(timespec="seconds"))
    entry = "\n".join(header) + "\n\n" + body
    if not entry.endswith("\n"):
        entry += "\n"
    with locked_log() as log:
        publish(path, entry, args.append)
        try:
            record(log, args.target, args.task, "receipt", "appended" if args.append else "written")
        except OSError as error:
            raise OSError(f"receipt saved at {path}, log update failed: {error}") from error
    print(path)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError) as error:
        sys.exit(f"bridge: {error}")
