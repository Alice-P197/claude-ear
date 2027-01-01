# STATUS · claude-ear

- 2027-01-01 21:2x · 克劳德（Claude Code）· 初始化仓库并推送到 GitHub 私有库 https://github.com/Alice-P197/claude-ear（main）
- 内容：ear.py（听写/声纹/朗读/截屏/摄像头/听歌识曲/会话调用层）、asr.js（SenseVoice + 3D-Speaker worker）、ear_mcp.py（MCP stdio 服务，14 个工具）、skills/claude-ear/SKILL.md、scripts/setup.ps1、requirements.txt、LICENSE(MIT)
- 不含：vendor（模型 230MB+ / sherpa 运行时，由 setup.ps1 下载）、data/voiceprints.json（主人声纹，不提交）、runtime（录音/转写记录）
- 本机长期工具：D:\work\scripts\longterm\tools\claude-ear（含 vendor、data、runtime）；命令垫片 C:\Users\Fischer\dev\bin\claude-ear.cmd
- 待办：远端公开前再检查 README/技能里称呼；给其它客户端配 MCP 接入实测（Claude Desktop / Codex / DSH / Antigravity）
