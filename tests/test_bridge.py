import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import shlex
import time
import sys
import tempfile
import unittest
from unittest import mock
from uuid import uuid4


PROJECT = Path(__file__).resolve().parents[1]
SENDER = PROJECT / "bin/to_codex.py"


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.bin = self.home / "stubs"
        self.bin.mkdir()
        self.index = self.home / ".codex/session_index.jsonl"
        self.index.parent.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), CODEX_HOME=str(self.index.parent),
                        CC_CODEX_BRIDGE_LOG_DIR=str(self.home / "log"),
                        PATH=str(self.bin) + os.pathsep + os.environ["PATH"])
        self.env.pop("CC_CODEX_BRIDGE_HOME", None)
        self.tool("claude", 'print("2.1.224 (Claude Code)")')
        self.tool("codex", """
import json, os, sys
from pathlib import Path
if sys.argv[1:] == ["--version"]:
    print("codex-cli 0.172.0")
    sys.exit()
assert sys.argv[1:3] == ["queue", "--thread"] and sys.argv[4] == "--message"
with (Path.home() / "calls").open("a") as f:
    print(json.dumps(sys.argv[3:]), file=f)
if sys.argv[3] == os.environ.get("MISSING"):
    print("Error: No active session found with this name", file=sys.stderr)
    sys.exit(1)
if os.environ.get("FAIL"):
    print("transport failed", file=sys.stderr)
    sys.exit(2)
""")

    def tool(self, name, source):
        path = self.bin / name
        path.write_text("#!" + sys.executable + "\n" + source)
        path.chmod(0o755)

    def command(self, *args):
        return subprocess.run(list(map(str, args)), env=self.env, capture_output=True,
                              text=True, timeout=10)

    def send(self, *args):
        return self.command(sys.executable, SENDER, *args)

    def calls(self):
        path = self.home / "calls"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def rows(self, *rows):
        self.index.write_text("".join(json.dumps(dict(id=key, thread_name=name)) + "\n"
                                      for key, name in rows))


class SenderTests(Sandbox):
    def test_message_and_log(self):
        body = "two lines\n第二行 $(false)"
        source = self.home / "body"
        source.write_text(body)
        r = self.send("example", "--task", "T1", "--kind", "question", "--reply-to",
                      "claude-1", "--file", source)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.calls(), [["example", "--message",
                         '【任务号 T1｜question｜回信至 claude-1】\n' + body +
                         '\n做完请运行：reply.py claude-1 --task T1 "结果摘要与文件路径"']])
        log = (self.home / "log/messages.jsonl").read_text()
        self.assertNotIn("two lines", log)
        self.assertEqual([json.loads(line)["state"] for line in log.splitlines()],
                         ["reserved", "queued"])

    def test_reply_command_quoting_and_message_kinds(self):
        window = "窗口 O'Brien $(demo)"
        task = "任务 2"
        for kind in ("task", "question", "receipt", "notify"):
            r = self.send("demo", "--kind", kind, "--reply-to", window, "--task", task, "check")
            self.assertEqual(r.returncode, 0, r.stderr)
            message = self.calls()[-1][-1]
            if kind in ("receipt", "notify"):
                self.assertNotIn("reply.py", message)
            else:
                cmd = message.splitlines()[-1].split("做完请运行：")[1]
                self.assertEqual(shlex.split(cmd), ["reply.py", window, "--task", task, "结果摘要与文件路径"])

    def test_concurrent_dedup(self):
        args = ("example", "--task", "T2", "--kind", "notify", "hello")
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.send(*args).returncode, range(4)))
        self.assertEqual(sorted(results), [0, 1, 1, 1])
        self.assertEqual(len(self.calls()), 1)
        self.assertIn("无需回复", self.calls()[0][-1])

    def test_uuid_fallback_once(self):
        session, renamed = str(uuid4()), str(uuid4())
        self.env["MISSING"] = "example"
        self.rows((renamed, "example"), (renamed, "different"), (session, "example"),
                  (session, "example"))
        r = self.send("example", "hello")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([r[0] for r in self.calls()], ["example", session])

    def test_duplicate_names_rejected(self):
        self.env["MISSING"] = "example"
        self.rows((str(uuid4()), "example"), (str(uuid4()), "example"))
        r = self.send("example", "hi")
        self.assertIn("2 exact matches", r.stderr)
        self.assertEqual(len(self.calls()), 1)

    def test_missing_index_and_uuid(self):
        self.env["MISSING"] = "example"
        self.assertNotEqual(self.send("example", "hi").returncode, 0)
        key = str(uuid4())
        self.env["MISSING"] = key
        self.rows((str(uuid4()), key))
        self.assertNotEqual(self.send(key, "hi").returncode, 0)
        self.assertEqual([r[0] for r in self.calls()], ["example", key])

    def test_uncertain_blocks_repeat(self):
        self.env["FAIL"] = "1"
        args = ("example", "--task", "T3", "--kind", "receipt", "hello")
        self.assertNotEqual(self.send(*args).returncode, 0)
        del self.env["FAIL"]
        self.assertIn("uncertain", self.send(*args).stderr)
        self.assertEqual(len(self.calls()), 1)

    def test_invalid_input(self):
        for args in [(), ("--task", "T1", "hi"), ("--kind", "receipt", "hi"),
                     ("--task", "T1", "--kind", "task", "hi"),
                     ("--file", "no-file", "hi"), ("  ",)]:
            self.assertNotEqual(self.send("example", *args).returncode, 0)
        self.assertEqual(self.calls(), [])


class ReceiptTests(Sandbox):
    window = "中文 窗口"
    task = "一号 任务"

    def write(self, *args):
        return self.command(PROJECT / "bin/reply.py", self.window, "--task", self.task, *args)

    def peek(self, *args):
        return self.command(PROJECT / "bin/wait_reply.py", self.window, "--task", self.task,
                            "--peek", *args)

    def test_file_and_metadata(self):
        root = self.home / "custom"
        self.env["CC_CODEX_BRIDGE_HOME"] = str(root)
        self.env.pop("CC_CODEX_BRIDGE_LOG_DIR")
        body = self.home / "body.md"
        body.write_text("摘要\nrelative/report.md\n")
        r = self.write("--from", "助手 一", "--file", body)
        self.assertEqual(r.returncode, 0, r.stderr)
        path = root / "inbox" / self.window / (self.task + ".md")
        content = path.read_text()
        self.assertEqual(Path(r.stdout.strip()), path)
        self.assertIn("# 任务号 " + self.task, content)
        self.assertIn("发件 Codex：助手 一", content)
        self.assertRegex(content, r"时间：\d{4}-\d{2}-\d{2}T")
        self.assertTrue(content.endswith(body.read_text()))
        self.assertEqual(self.peek().stdout, content)
        log = (root / "log/messages.jsonl").read_text()
        self.assertEqual(json.loads(log)["state"], "written")
        self.assertNotIn("report.md", log)

    def test_duplicate_and_concurrent_appends(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            first = list(pool.map(lambda _: self.write("first").returncode, range(4)))
            self.assertEqual(sorted(first), [0, 1, 1, 1])
            extras = list(pool.map(lambda i: self.write("--append", f"extra-{i}").returncode, range(4)))
        self.assertEqual(extras, [0] * 4)
        reply = self.peek().stdout
        self.assertEqual(reply.count("first"), 1)
        for i in range(4):
            self.assertEqual(reply.count(f"extra-{i}"), 1)

    def test_timeout_peek_and_late_receipt(self):
        start = time.monotonic()
        r = self.command(PROJECT / "bin/wait_reply.py", self.window, "--task", self.task,
                         "--timeout", "0.12")
        self.assertGreaterEqual(time.monotonic() - start, 0.12)
        self.assertEqual(r.returncode, 2)
        self.assertIn("未收到回执，可稍后用 --peek 再查", r.stderr)
        self.assertEqual(self.peek("--timeout", "3600").returncode, 2)
        self.assertEqual(self.write("late reply").returncode, 0)
        self.assertIn("late reply", self.peek().stdout)

    def test_background_waiter(self):
        with subprocess.Popen([PROJECT / "bin/wait_reply.py", self.window, "--task", self.task,
                               "--timeout", "1"], env=self.env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as waiter:
            time.sleep(0.15)
            self.assertIsNone(waiter.poll())
            self.assertEqual(self.write("ready").returncode, 0)
            out, err = waiter.communicate(timeout=8)
            self.assertEqual(waiter.returncode, 0, err)
            self.assertEqual(out, self.peek().stdout)

    def test_reader_sees_only_committed_versions(self):
        import importlib.util
        with mock.patch.object(sys, "path", [str(PROJECT / "bin")] + sys.path):
            spec = importlib.util.spec_from_file_location("reply", PROJECT / "bin/reply.py")
            reply = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(reply)
        path = self.home / ".cc-codex-bridge/inbox" / self.window / (self.task + ".md")
        rename = os.replace
        # Pause the actual publisher immediately before each rename and run a real reader.
        for prior, entry in [(None, "first\n"), ("first\n", "second\n")]:
            def inspect_then_rename(staged, dest):
                self.assertTrue(Path(staged).read_text().endswith(entry))
                r = self.peek()
                self.assertEqual((r.returncode, r.stdout), (2, "") if prior is None else (0, prior))
                rename(staged, dest)
            with mock.patch.object(reply.os, "replace", side_effect=inspect_then_rename):
                reply.publish(path, entry, append=prior is not None)
        self.assertEqual(self.peek().stdout, "first\n\n---\n\nsecond\n")

    def test_reject_unsafe_paths(self):
        for name in ("..", "/abs", "dir/part"):
            self.assertNotEqual(self.command(PROJECT / "bin/reply.py", name, "--task", "T", "x").returncode, 0)
            self.assertNotEqual(self.send("demo", "--task", name, "--kind", "task",
                                          "--reply-to", "window", "x").returncode, 0)
        self.assertFalse((self.home / ".cc-codex-bridge").exists())


@unittest.skipUnless(sys.platform == "darwin", "installer targets macOS")
class InstallTests(Sandbox):
    def test_install_run_restore_uninstall(self):
        link = self.home / ".local/bin/to_codex.py"
        link.parent.mkdir(parents=True)
        link.symlink_to("original-link")
        skill = self.home / ".claude/skills/connect-codex/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("existing skill")
        (skill.parent / "notes").write_text("keep")
        result = self.command(PROJECT / "install.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(self.command(PROJECT / "install.sh").returncode, 0)
        self.assertEqual(self.command(link, "demo", "hello").returncode, 0)
        self.env["CC_CODEX_BRIDGE_HOME"] = str(self.home / "data")
        writer = link.with_name("reply.py")
        reader = link.with_name("wait_reply.py")
        self.assertEqual(self.command(writer, "window", "--task", "W", "installed").returncode, 0)
        self.assertIn("installed", self.command(reader, "window", "--task", "W", "--peek").stdout)
        self.assertEqual(skill.read_bytes(), (PROJECT / "skills/connect-codex/SKILL.md").read_bytes())
        self.assertEqual(self.command(PROJECT / "uninstall.sh").returncode, 0)
        self.assertFalse(os.path.lexists(writer))
        self.assertFalse(os.path.lexists(reader))
        self.assertTrue((self.home / "data/inbox/window/W.md").is_file())
        self.assertEqual(os.readlink(link), "original-link")
        self.assertEqual(skill.read_text(), "existing skill")
        self.assertEqual((skill.parent / "notes").read_text(), "keep")
        self.assertFalse((self.home / ".cc-codex-bridge").exists())
        self.assertEqual(self.command(PROJECT / "uninstall.sh").returncode, 0)

    def test_modified_file_preserved(self):
        self.assertEqual(self.command(PROJECT / "install.sh").returncode, 0)
        skill = self.home / ".claude/skills/connect-codex/SKILL.md"
        skill.write_text("user changes")
        self.assertNotEqual(self.command(PROJECT / "uninstall.sh").returncode, 0)
        self.assertEqual(skill.read_text(), "user changes")
        skill.unlink()  # The temporary user's conflict resolution.
        self.assertEqual(self.command(PROJECT / "uninstall.sh").returncode, 0)

    def test_minimum_versions(self):
        for tool, version in [("claude", "2.1.223"), ("codex", "0.171.99")]:
            with self.subTest(tool=tool):
                self.tool(tool, f"print({version!r})")
                self.assertNotEqual(self.command(PROJECT / "install.sh").returncode, 0)
                self.assertFalse((self.home / ".cc-codex-bridge").exists())
                self.tool(tool, 'print("2.1.224")')
