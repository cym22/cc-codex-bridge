#!/usr/bin/env python3
"""Send a message to an existing local Codex session."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from uuid import UUID

sys.dont_write_bytecode = True
from bridge_store import locked_log, receipt_name, record


def label(value):
    if not value.strip() or len(value) > 160 or any(not c.isprintable() for c in value):
        raise argparse.ArgumentTypeError("expected a nonempty, single-line name")
    return value


def envelope_field(value):
    if any(c in value for c in "【】｜"):
        raise argparse.ArgumentTypeError("envelope delimiters are reserved")
    return label(value)


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=label)
    parser.add_argument("--task", type=envelope_field)
    parser.add_argument("--kind", choices=("task", "question", "receipt", "notify"))
    parser.add_argument("--reply-to", type=envelope_field)
    parser.add_argument("--file", type=Path, help="read message from a UTF-8 file")
    parser.add_argument("text", nargs="*")
    args = parser.parse_intermixed_args(argv)
    if bool(args.task) != bool(args.kind):
        parser.error("--task and --kind are used together")
    if args.kind in ("task", "question") and not args.reply_to:
        parser.error("tasks and questions require --reply-to")
    if args.kind in ("task", "question"):
        try:
            receipt_name(args.reply_to)
            receipt_name(args.task)
        except argparse.ArgumentTypeError as error:
            parser.error(str(error))
    if args.reply_to and not args.task:
        parser.error("--reply-to requires --task")
    if bool(args.file) == bool(args.text):
        parser.error("supply message text or --file")
    body = args.file.read_text(encoding="utf-8") if args.file else " ".join(args.text)
    if not body.strip():
        parser.error("empty message")
    if args.task:
        fields = ["任务号 " + args.task, args.kind]
        if args.reply_to:
            fields.append("回信至 " + args.reply_to)
        if args.kind in ("receipt", "notify"):
            fields.append("无需回复")
        body = "【" + "｜".join(fields) + "】\n" + body
    if args.kind in ("task", "question"):
        command = shlex.join(["reply.py", args.reply_to, "--task", args.task])
        body += f'\n做完请运行：{command} "结果摘要与文件路径"'
    return args, body


def uuid_value(value):
    try:
        return str(UUID(value))
    except (TypeError, AttributeError, ValueError):
        return None


class Rejected(ValueError):
    """The CLI has definitively rejected this delivery."""


def resolve_name(name):
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    names = {}
    try:
        with (home / "session_index.jsonl").open(encoding="utf-8") as index:
            for line in index:
                if not line.strip():
                    continue
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("invalid index entry")
                session = uuid_value(row.get("id"))
                if session and isinstance(row.get("thread_name"), str):
                    names[session] = row["thread_name"]
    except (OSError, ValueError) as error:
        raise Rejected("cannot read the local session index") from error
    matches = [session for session, title in names.items() if title == name]
    if len(matches) != 1:
        raise Rejected(f"index contains {len(matches)} exact matches for {name!r}")
    return matches[0]


def queue(target, body):
    return subprocess.run(["codex", "queue", "--thread", target, "--message", body],
                          capture_output=True, text=True, timeout=30)


def missing(result):
    return bool(re.search(r"(?im)^\s*(?:error:\s*)?no active session found\b",
                          result.stderr or result.stdout))


def deliver(target, body):
    result = queue(target, body)
    if result.returncode and missing(result) and not uuid_value(target):
        result = queue(resolve_name(target), body)
    if result.returncode:
        if missing(result):
            raise Rejected("Codex found no active session")
        raise RuntimeError(f"codex queue exited with status {result.returncode}")
    return "queued"


def send(args, body):
    with locked_log() as log:
        if args.task:
            log.seek(0)
            prior = None
            for line in log:
                row = json.loads(line)
                if not isinstance(row, dict) or not line.endswith("\n"):
                    raise ValueError("incomplete bridge log")
                if (row["task"], row["kind"]) == (args.task, args.kind):
                    prior = row["state"]
            if prior not in (None, "rejected"):
                raise ValueError(f"duplicate task and kind ({prior})")

        record(log, args.target, args.task, args.kind, "reserved")
        try:
            state = deliver(args.target, body)
        except (FileNotFoundError, Rejected):
            record(log, args.target, args.task, args.kind, "rejected")
            raise
        except (OSError, RuntimeError, subprocess.SubprocessError):
            record(log, args.target, args.task, args.kind, "uncertain")
            raise
        record(log, args.target, args.task, args.kind, state)
        return state


def main(argv):
    os.umask(0o077)
    try:
        args, body = parse(argv)
        print(send(args, body))
    except subprocess.TimeoutExpired:
        print("queue timed out; check the recipient before retrying", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        print(f"bridge: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
