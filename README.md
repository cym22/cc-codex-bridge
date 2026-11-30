# cc-codex-bridge

**让你 Mac 上开着的 Claude Code 和 Codex 互相派活、自动回信。**

你只跟 Claude 说一句「让 Codex 去做」，它就把活投进你**已经开着的那个 Codex 窗口**。Codex 干完写回执，Claude 自动醒来接着验收。你不用在两个窗口之间来回复制粘贴。

![流程图](docs/flow.png)

## 为什么做这个

- Claude 额度贵，Codex 额度松：Claude 当包工头，体力活分给 Codex。
- 常见做法是让一方**另起一个新的 AI 进程**（`codex exec` / `claude -p`），新进程没有上下文。这个工具投进你正在用的原窗口，对方记得你们之前聊过什么。
- 没有后台服务，不用开端口，只用两家官方 CLI 的公开功能。

## 安装（1 分钟）

需要：macOS、Python 3.8+、Claude Code ≥ 2.1.224、Codex CLI ≥ 0.172。

```sh
git clone https://github.com/cym22/cc-codex-bridge.git
cd cc-codex-bridge
./install.sh
```

装完后，`~/.local/bin` 里会多出三个命令（`to_codex.py`、`reply.py`、`wait_reply.py`），Claude Code 里会多出一个技能 `connect-codex`。`~/.local/bin` 不在 PATH 里的话，把它加进去。

## 用法（3 步）

1. **开 Claude 窗口并起名**：`claude -n claude-1`（已开着的窗口打 `/rename claude-1`）。
2. **开 Codex 窗口**：`codex`，**先随便聊一句**，等它回完再打 `/rename codex-1`。
   > ⚠️ 第一句就打 `/rename` 会变成会话标题，改名失败。
3. **回到 Claude 窗口说**：「连 Codex，它叫 codex-1」。

看到 Claude 说「通了」，就可以说「让 Codex 把 xx 做了」。

## 它是怎么工作的

| 方向 | 做法 |
|---|---|
| Claude → Codex | `to_codex.py` 调用 Codex 自带的 `codex queue`，把消息排进原窗口的队列 |
| Codex → Claude | Codex 做完运行 `reply.py`，回执写到 `~/.cc-codex-bridge/inbox/<Claude窗口名>/<任务号>.md` |
| Claude 怎么醒 | 派活后，Claude 在后台运行 `wait_reply.py` 等回执；回执一到，后台任务结束，Claude Code 会通知并唤醒原窗口 |

每条消息都带任务号。同一个任务号不会重复投递，所有记录写在 `~/.cc-codex-bridge/log/`。

## 常见问题

- **报 “No active session found”**：Codex 窗口刚开，按名字找不到它。脚本会自动换成会话 UUID 再投一次，一般不用管。
- **Claude 窗口中途关掉了**：回执文件还在。重开窗口后问一句「那个任务做完没」，Claude 会用 `wait_reply.py … --peek` 去查。
- **Codex 提示没权限写文件**：允许它写 `~/.cc-codex-bridge`。
- **能不能发图片和数据**：放在两边都能访问的文件夹里，消息里只写路径。

## 手动命令

```sh
to_codex.py codex-1 --task T1 --kind task --reply-to claude-1 "检查 README 的安装步骤"
wait_reply.py claude-1 --task T1          # Claude 侧，后台等待
reply.py claude-1 --task T1 "改好了，见 README.md"   # Codex 侧
wait_reply.py claude-1 --task T1 --peek   # 只查一次，不等待
```

## 限制

- 只支持 macOS，且两个窗口要在同一台电脑上。
- 依赖 `codex queue` 和 Claude Code 的后台任务通知，两家 CLI 大改版时可能需要跟着更新。

## 卸载

```sh
./uninstall.sh
```

只删除安装时装进去的文件。之前被覆盖的文件会从备份恢复，日志和回执会保留。

## 测试

```sh
python3 -B -m unittest discover -s tests -v
```

---

## English

**Let the Claude Code and Codex windows already open on your Mac hand off work to each other and reply automatically.**

Tell Claude "have Codex do it". The task lands in the Codex window you already have open, so it keeps its context. When Codex finishes, it writes a receipt, and Claude wakes up and reviews the result. There is no daemon and no extra model process; the bridge only uses public features of both CLIs.

**Install:** `git clone … && cd cc-codex-bridge && ./install.sh` (macOS, Python 3.8+, Claude Code ≥ 2.1.224, Codex CLI ≥ 0.172).

**Use:**
1. Start Claude with `claude -n claude-1`.
2. Start `codex`, chat once, then run `/rename codex-1`. Renaming in the first message turns it into the title instead.
3. Tell Claude: "connect codex codex-1".

**How it works:** Claude → Codex goes through `codex queue`. Codex → Claude goes through `reply.py`, which writes a receipt file. Claude waits for it with `wait_reply.py` running as a background Bash task, and finishing that task wakes the original Claude window.

[MIT License](LICENSE)
