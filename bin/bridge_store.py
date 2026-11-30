"""Shared paths, receipt names and metadata-only delivery log."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path


def bridge_home():
    return Path(os.environ.get("CC_CODEX_BRIDGE_HOME") or Path.home() / ".cc-codex-bridge")


def receipt_name(value):
    if (not value.strip() or value in (".", "..") or value.startswith("-")
            or len(value.encode("utf-8")) > 252 or not value.isprintable()
            or any(c in value for c in "/【】｜")):
        raise argparse.ArgumentTypeError("expected a single, printable window name or task ID")
    return value


def receipt_path(target, task):
    inbox = bridge_home() / "inbox"
    recipient = inbox / target
    path = recipient / (task + ".md")
    for component in (inbox, recipient, path):
        if component.is_symlink():
            raise ValueError(f"unexpected link at {component}")
    return path


@contextmanager
def locked_log():
    root = Path(os.environ.get("CC_CODEX_BRIDGE_LOG_DIR") or bridge_home() / "log")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (root / "messages.jsonl").open("a+", encoding="utf-8") as log:
        fcntl.flock(log, fcntl.LOCK_EX)
        yield log


def record(log, target, task, kind, state):
    row = dict(time=datetime.now(timezone.utc).isoformat(), target=target,
               task=task, kind=kind, state=state)
    log.write(json.dumps(row, ensure_ascii=False) + "\n")
    log.flush()
    os.fsync(log.fileno())
