"""Install from this checkout. Undo only files recorded by this installer."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from uuid import uuid4

SOURCE = Path(__file__).resolve().parents[1]
HOME_DIR = Path.home()
ROOT = HOME_DIR / ".cc-codex-bridge"
STATE = ROOT / "installation.json"


def prerequisites():
    if platform.system() != "Darwin":
        raise ValueError("macOS is required")
    if sys.version_info < (3, 8):
        raise ValueError("Python 3.8 or newer is required")
    for tool, minimum in (("claude", (2, 1, 224)), ("codex", (0, 172, 0))):
        output = subprocess.check_output([tool, "--version"], text=True, timeout=15)
        version = re.search(r"\b(\d+)\.(\d+)(?:\.(\d+))?", output)
        if not version or tuple(map(int, version.groups("0"))) < minimum:
            raise ValueError(f"{tool} requires version {'.'.join(map(str, minimum))} or newer")


def contents():
    files = {}
    for src in sorted((SOURCE / "bin").glob("*.py")):
        dest = ROOT / "bin" / src.name
        files[dest] = ("file", src)
        if src.name in ("to_codex.py", "reply.py", "wait_reply.py"):
            files[HOME_DIR / ".local/bin" / src.name] = ("link", dest)
    files[HOME_DIR / ".claude/skills/connect-codex/SKILL.md"] = (
        "file", SOURCE / "skills/connect-codex/SKILL.md")
    return files


def fingerprint(path):
    if path.is_symlink():
        return "link:" + os.readlink(path)
    if path.is_file():
        return "file:" + hashlib.sha256(path.read_bytes()).hexdigest()
    return None


def remember(state):
    with tempfile.NamedTemporaryFile("w", dir=ROOT, delete=False) as tmp:
        json.dump(state, tmp)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, STATE)


def backup_path(path, tag):
    return path.with_name(path.name + ".bridge-backup-" + tag)


def uninstall():
    if not STATE.exists():
        print("No recorded installation.")
        return
    state = json.loads(STATE.read_text())
    if not re.fullmatch("[0-9a-f]{32}", state["tag"]):
        raise ValueError("invalid backup identifier")
    pending = []
    for key in reversed(list(state["files"])):
        info = state["files"][key]
        path = HOME_DIR / key
        if Path(key).is_absolute() or ".." in Path(key).parts:
            raise ValueError("invalid installation record")
        backup = backup_path(path, state["tag"])
        exists = os.path.lexists(path)
        if info["original"] and not os.path.lexists(backup):
            if exists and fingerprint(path) == info["original"]:
                pass  # The original was never moved, or was already restored.
            else:
                pending.append(key)
                continue
        else:
            if exists:
                if fingerprint(path) != info["installed"]:
                    pending.append(key)
                    continue
                path.unlink()
            if os.path.lexists(backup):
                backup.rename(path)
        del state["files"][key]
        remember(state)
    for key in reversed(state["dirs"]):
        directory = HOME_DIR / key
        if not Path(key).is_absolute() and ".." not in Path(key).parts:
            try:
                directory.rmdir()
            except OSError:
                pass  # Existing user files can keep a directory alive.
    if pending:
        raise ValueError("kept changed files or unresolved backups: " + ", ".join(pending))
    STATE.unlink()
    if state["created_root"]:
        try:
            ROOT.rmdir()
        except OSError:
            pass
    print("Uninstalled. Existing backups restored; logs retained if present.")


def install():
    prerequisites()
    if os.path.lexists(STATE):
        raise ValueError("installation record already exists; run uninstall.sh before reinstalling")
    items = contents()
    state = dict(tag=uuid4().hex, created_root=not ROOT.exists(), dirs=[], files={})
    directories = set()
    for dest, (kind, src) in items.items():
        original = fingerprint(dest)
        if os.path.lexists(dest) and not original:
            raise ValueError(f"expected a file or link at {dest}")
        if kind == "file" and not src.is_file():
            raise ValueError(f"missing package file: {src.name}")
        installed = fingerprint(src) if kind == "file" else "link:" + str(src)
        state["files"][str(dest.relative_to(HOME_DIR))] = dict(original=original, installed=installed)
        for directory in dest.parents:
            if directory in (HOME_DIR, ROOT) or directory.exists():
                break
            directories.add(directory)
    state["dirs"] = [str(d.relative_to(HOME_DIR)) for d in sorted(directories, key=lambda d: (len(d.parts), str(d)))]
    ROOT.mkdir(exist_ok=True, mode=0o700)
    remember(state)
    try:
        for key in state["dirs"]:
            (HOME_DIR / key).mkdir(mode=0o700)
        for dest, (kind, src) in items.items():
            if os.path.lexists(dest):
                backup = backup_path(dest, state["tag"])
                dest.rename(backup)
                print(f"Backup: {backup}")
            if kind == "link":
                dest.symlink_to(src)
            else:
                with tempfile.TemporaryDirectory(dir=dest.parent) as staging:
                    staged = Path(staging) / dest.name
                    shutil.copy2(src, staged)
                    os.replace(staged, dest)
    except BaseException:
        uninstall()
        raise
    print("Installed. Add ~/.local/bin to PATH if needed.")


def main():
    os.umask(0o077)
    fd = os.open(HOME_DIR, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        if sys.argv[1:] == ["install"]:
            install()
        elif sys.argv[1:] == ["uninstall"]:
            uninstall()
        else:
            raise ValueError("expected install or uninstall")
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"bridge installer: {error}")
