---
name: connect-codex
description: 用户说「连 Codex，它叫 xxx」「让 Codex 做……」或 “connect codex xxx” 时，将握手或任务投到已打开的指定 Codex 窗口。
---

# 连接 Codex

1. 从用户的话里取 Codex 窗口的完整名字。用 `claude agents --json` 查本 Claude 窗口的名字，只取当前会话对应的交互记录。可用本轮 Bash 进程的祖先进程 PID 与记录中的 PID 匹配。无法唯一对应时问用户本窗口叫什么；尚未命名时，请用户先 `/rename claude-1`。不要猜测最近活动的是哪一个窗口。
2. 在 Bash 中运行 `uuidgen`，为握手生成新任务号并记住返回值。将下面的窗口名和示例任务号替换为实际值。后续 Bash 调用使用同一个实际任务号。

   ```sh
   to_codex.py 'codex-1' --task 'T-example' --kind question --reply-to 'claude-1' \
     '请回复「握手收到」和当前 Codex 窗口名。'
   ```

3. 收到 `queued` 后，立即调用本会话的 **Bash 工具**运行以下命令，并将工具参数 **`run_in_background: true`**。让 Bash 工具管理后台任务，保留它返回的任务 ID。每个 `task` 和 `question` 都要这样等待对应回执。

   ```sh
   wait_reply.py 'claude-1' --task 'T-example'
   ```

4. 后台任务结束时，读任务输出中的回执。若通知只有输出文件路径，读取该文件。核对任务号和握手内容，确实收到这次握手回执后才告诉用户「通了」。超时、等待中断或窗口重开后，用原收件名和任务号运行 `wait_reply.py 'claude-1' --task 'T-example' --peek`。退出码 2 表示尚未收到，可继续等待同一任务号。
5. 后续派活每次用新任务号和 `--kind task`。正文写清授权范围、允许修改的文件和验收条件。发送脚本会附上 Codex 要执行的 `reply.py` 指令。复杂任务或结果可用 `--file` 传入 UTF-8 正文；图片和数据只传共享路径。收到回执后，Claude 检查实际交付文件和验证结果，再向用户报告。
