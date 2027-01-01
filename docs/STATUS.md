# STATUS · claude-ear

- 2027-01-01 · 初始版本：`ear.py`（常驻听写 / 声纹 / 朗读 / 截屏 / 摄像头 / 听歌识曲 / 会话调用层）、`asr.js`（SenseVoice + 3D-Speaker worker）、`ear_mcp.py`（MCP stdio 服务，14 个工具）、`skills/claude-ear/SKILL.md`、`scripts/setup.ps1`、`requirements.txt`、`LICENSE`（MIT）。
- 2027-01-01 · 官方 Claude Desktop 接入实测通过：`Settings → Developer → Local MCP servers → Edit config` 的 `claude_desktop_config.json` 加 `mcpServers.claude-ear`（`python <路径>/ear_mcp.py`），重启后 Plugins 出现 claude-ear 和 14 个工具（截图 `docs/claude-desktop-plugin.png`）。
- 2027-01-01 · 文案脱敏：去掉个人称谓与本机路径，统一称「用户」；`LICENSE` 改成 `claude-ear contributors`。
- 仓库不含：`vendor/`（模型与 sherpa 运行时，由 `setup.ps1` 下载）、`data/voiceprints.json`（用户声纹）、`runtime/`（录音与转写记录）。
- 待办：公开前把旧提交里的旧措辞压成干净历史；Codex / DSH / Antigravity 的 MCP 接入实测。
