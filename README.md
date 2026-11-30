# cc-codex-bridge

**English** | [简体中文](README.zh-CN.md)

**Let the Claude Code and Codex windows already open on your Mac hand off work to each other and reply automatically.**

A tiny, dependency-free bridge between **Claude Code** (Anthropic) and **OpenAI Codex CLI**: two terminal AI coding agents working together as a team, with no server and no new sessions.

Tell Claude "have Codex do it". The task lands in **the Codex window you already have open**. When Codex finishes, it writes a receipt, and Claude wakes up by itself to review the result. You no longer have to copy and paste between two AI windows.

![How it works](docs/flow.png)

## Why

- **Claude is the lead, Codex does the heavy lifting.** Spend your Claude quota on planning and review, and hand the grunt work to Codex.
- **It keeps the context.** The usual approach is to spin up a *new* AI process (`codex exec` / `claude -p`), which knows nothing about your conversation. This bridge delivers to the window you are already using, so the other side remembers what you've discussed.
- **No daemon, no ports.** The bridge uses only public features of the two official CLIs.

## Install (1 minute)

Requires macOS, Python 3.8+, Claude Code ≥ 2.1.224 and Codex CLI ≥ 0.172.

```sh
git clone https://github.com/cym22/cc-codex-bridge.git
cd cc-codex-bridge
./install.sh
```

This adds three commands to `~/.local/bin` (`to_codex.py`, `reply.py` and `wait_reply.py`) and a Claude Code skill named `connect-codex`. Make sure `~/.local/bin` is on your `PATH`.

## Usage (3 steps)

1. **Open Claude and give it a name:** `claude -n claude-1`. In a window that is already open, type `/rename claude-1`.
2. **Open Codex:** run `codex`, **say anything first**, wait for the reply, then type `/rename codex-1`.
   > ⚠️ If `/rename` is your very first message, it becomes the session title and the rename fails.
3. **Back in Claude, say:** "connect codex codex-1".

Once Claude says it's connected, just say "have Codex do X".

## How it works

| Direction | Mechanism |
|---|---|
| Claude → Codex | `to_codex.py` calls Codex's built-in `codex queue`, which adds the message to the open window's queue |
| Codex → Claude | When Codex finishes, it runs `reply.py`, which writes a receipt to `~/.cc-codex-bridge/inbox/<claude-window>/<task-id>.md` |
| How Claude wakes up | After sending a task, Claude runs `wait_reply.py` as a background task. When the receipt arrives, that task exits, and Claude Code notifies and wakes the original window |

Every message carries a task ID, and the same task ID is never delivered twice. Everything is logged to `~/.cc-codex-bridge/log/`.

## FAQ

- **Can Claude Code send tasks to OpenAI Codex CLI (and get results back)?** Yes, that is exactly what this tool does, in both directions.
- **Is this an MCP server?** No. It is three small Python scripts plus one Claude Code skill.
- **"No active session found"**: the Codex window was opened only a moment ago and can't be found by name yet. The script automatically retries once with the session UUID, so you usually don't need to do anything.
- **I closed the Claude window halfway through**: the receipt file is still there. Reopen the window and ask "is that task done?"; Claude checks with `wait_reply.py … --peek`.
- **Codex says it can't write the file**: allow it to write to `~/.cc-codex-bridge`.
- **Can I send images or data?**: put them in a folder both sides can read, and send only the path.

## Manual commands

```sh
to_codex.py codex-1 --task T1 --kind task --reply-to claude-1 "Check the install steps in README"
wait_reply.py claude-1 --task T1                       # Claude side, runs in the background
reply.py claude-1 --task T1 "Done, see README.md"      # Codex side
wait_reply.py claude-1 --task T1 --peek                # check once without waiting
```

## Limitations

- macOS only, and both windows must be on the same machine.
- The bridge relies on `codex queue` and Claude Code's background-task notifications. A major release of either CLI may require an update.

## Uninstall

```sh
./uninstall.sh
```

This removes only what the installer added. Any file the installer replaced is restored from its backup. Logs and receipts are kept.

## Tests

```sh
python3 -B -m unittest discover -s tests -v
```

[MIT License](LICENSE)
