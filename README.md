# claude-ear

给 Claude 等 AI 装上的**耳朵、嘴和眼睛**：常驻听写（本地 SenseVoice）+ 声纹只认用户（3D-Speaker，自动排除自己的朗读声）+ 朗读（edge-tts）+ 截屏/摄像头 + 听歌识曲（Shazam / 系统媒体会话 / librosa）。
带一个 **MCP 服务**（`ear_mcp.py`）和一条命令（`ear.py` / `claude-ear`），任何认 MCP 或能跑命令的客户端都能「打个电话，一边通话一边干活」：对话连续、不丢话，新话进队列，用户说停才停。
  ![claude-ear 在 Claude Desktop 的插件页](docs/claude-desktop-plugin.png)
## 能做什么

- **听写** `listen`：麦克风常开，VAD 切句，本地 SenseVoice 转写；`--owner-only` 时先用声纹筛：只认登记过的用户声纹，其他声音（包括自己的 TTS 回声、电视）直接跳过。
- **等话** `wait`：阻塞等下一句新话，打印 `NEW_SPEECH: 时间 | 文字` 并推进已读指针；连着说的几句会等 `--grace` 秒一起收。不丢话。
- **朗读** `say`：edge-tts 中文女声，逐句朗读；`--bg` 后台朗读立刻返回；说完响一声提示音（`--no-cue` 可关）。
- **提示音**：听到用户说话响「叮铃」（上行两音）；每次朗读说完响「铃咚」（下行两音）。
- **眼睛** `look` 截全屏、`cam` 摄像头抓一帧。
- **听音乐** `music`：录系统回环（默认）或麦克风几秒，给出 Shazam 认歌结果、系统正在播放（SMTC）、librosa 特征；`sniff` 只看媒体会话，`identify <文件>` 认一个音频文件。
- **声纹** `enroll <名字> <wav...>`：1–3 段 16k 单声道 wav，存到 `data/voiceprints.json`（512 维 embedding）。
- **清理** `clear`：清掉录音与转写记录（保留声纹）。

## 快速开始（Windows 10/11）

需要：Python 3.11+、Node.js 18+、ffmpeg（在 PATH 里，或设环境变量 `CLAUDE_EAR_FFMPEG` / `CLAUDE_EAR_FFMPEG_DIR`）、Git。

```powershell
pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1   # 取 vendor 包（模型 + sherpa 运行时）到 vendor\
python ear.py enroll 我 我的录音1.wav 我的录音2.wav            # 录入用户声纹（1–3 段 16k 单声道 wav）
python ear.py on                                             # 打开常驻耳朵（只认用户声纹）
python ear.py say "你好，我在听"                               # 试一下朗读
python ear.py status                                         # 看状态
```

`setup.ps1` 做的事：先从本仓库的 GitHub Release 下载 `claude-ear-vendor-win64.zip`（约 200 MB，含 SenseVoice int8 模型、3D-Speaker 声纹模型和 `sherpa-onnx-node` 运行时），解压到 `vendor\`。Release 取不到时自动回退：在 `vendor\` 里 `npm install sherpa-onnx-node`，再从 k2-fsa/sherpa-onnx 的 GitHub Releases 下载解压 `sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17` 与 `3dspeaker_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx`。模型已经就位时重复运行是空操作。

## 一通电话怎么开（任何 Claude 会话照做）

1. `python ear.py on` —— 打开常驻耳朵（后台进程）。
2. `python ear.py wait` —— **放到后台跑**：等到新话返回 `NEW_SPEECH: 时间 | 文字`，已读指针前移。
3. 被通知后：读句子 → 该干活干活 → `python ear.py say "要说的话" --bg`（后台朗读不耽误活）。
4. 马上再起一个后台 `wait`。中间照常工作；新话都在队列里，不丢。

回复会被朗读，所以口语、短句；不要 Markdown、列表、表情。

## 命令一览

| 命令 | 作用 |
|---|---|
| `on` / `off` / `status` | 常驻耳朵开 / 关 / 状态 JSON |
| `wait [--seconds N] [--grace 2.2]` | 后台等新话；返回新话并推进已读指针 |
| `pending` / `ack` / `heard [--tail N]` | 看未读 / 全部标已读 / 看最近听到的 |
| `say "文字"` / `say --stdin` / `--bg` / `--no-cue` | 朗读（前台 / 读 stdin / 后台 / 不响提示音） |
| `look` / `cam [--width 640]` | 截屏到 `runtime/screen_eye.png` / 摄像头到 `runtime/cam_eye.jpg` |
| `listen [--seconds N] [--owner-only] [--no-music]` | 前台听写（调试用；`on` 用的就是 `listen --owner-only`） |
| `wait` 等话流程见上 | |
| `music [--seconds 8] [--source loopback\|mic]` / `sniff` / `identify <文件>` | 听歌识曲 / 系统正在播放 / 认文件 |
| `transcribe <wav>` / `enroll <名字> <wav...>` | 转写一个 wav / 录入声纹 |
| `clear` | 清掉录音、转写记录、日志（保留声纹） |
| `devices` | 列输入设备 |

朗读默认 `zh-CN-XiaoxiaoNeural`，可用 `--voice` `--rate` `--vol` 调。

## MCP 接入（任何 MCP 客户端）

服务命令：`python <安装路径>/ear_mcp.py`（stdio，零第三方依赖）。工具 14 个：
`ear_on` `ear_off` `ear_status` `ear_wait` `ear_say` `ear_heard` `ear_pending` `ear_ack` `ear_look` `ear_cam` `ear_music` `ear_sniff` `ear_transcribe` `ear_clear`。

- **Claude Code**：`claude mcp add claude-ear -- python <安装路径>/ear_mcp.py`
- **Claude Desktop**（官方版）：打开 Settings → Developer → Local MCP servers → **Edit config**，在 `claude_desktop_config.json` 里加上（已有别的字段就保留，只加 `mcpServers` 这一项），然后重启 Claude Desktop；Plugins 里会出现 claude-ear 和它的 14 个工具：
  ```json
  { "mcpServers": { "claude-ear": { "command": "python", "args": ["C:/path/to/claude-ear/ear_mcp.py"] } } }
  ```

- **Codex**（`~/.codex/config.toml`）：
  ```toml
  [mcp_servers.claude-ear]
  command = "python"
  args = ["C:/path/to/claude-ear/ear_mcp.py"]
  ```
- 其它认 MCP stdio 的客户端：command=`python`，args=`["…/ear_mcp.py"]`。

接上后对 AI 说「打个电话」：它调用 `ear_on` → `ear_wait` → 自己想回复 → `ear_say` → 再 `ear_wait`。

## 隐私与数据

- **使用前请明确授权**：启动常驻耳朵、截屏、摄像头或系统回环录音前，应获得设备主人和空间内在场人员的知情同意。麦克风、摄像头和屏幕可能包含密码、聊天、文档、联系人或其他敏感内容。
- **留在本机**：录音片段 `runtime/clips/`（只留最近 80 段）、转写 `runtime/heard.jsonl`、声纹 `data/voiceprints.json`（512 维向量，不含原始音频）、截屏/摄像头帧 `runtime/*.png|jpg`。
- **会联网的只有两处**：
  - 朗读 `edge-tts`：把要念的**文字**发给微软语音服务（不想要就别用 `say`，或改成系统 SAPI）。
  - 认歌 `music` / `identify`：Shazam 只收音频指纹（只在调用时发送）。
- `clear` 一键清空录音与转写；`off` 关耳朵；声纹文件已在 `.gitignore` 里，不要提交。
- 卸载时删除整个克隆目录，以及由第三方下载产生的 `vendor/` 和 `data/`；详见 [SECURITY.md](SECURITY.md)。

## 安装与供应链安全

Python 依赖版本固定在 `requirements.txt`。安装时建议使用独立虚拟环境：

```powershell
py -3.11 -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install -r requirements.txt
```

项目会从 GitHub Release 下载约 200 MB 的 Windows vendor 包。安装脚本会校验该资产的 SHA-256 摘要；摘要不匹配时不会解压，并会回退到独立的 npm/模型下载流程。升级依赖或模型时，应同步审查并更新对应摘要。

## 目录结构

```
ear.py          主程序（听/等/说/看/听歌/声纹/会话调用层）
asr.js          Node worker：SenseVoice 转写 + 3D-Speaker 声纹（stdin/stdout JSON 行）
ear_mcp.py      MCP stdio 服务（14 个工具）
skills/claude-ear/SKILL.md   给 Claude 用的技能说明
scripts/setup.ps1            安装 vendor 依赖与模型
requirements.txt
vendor/         运行时与模型（不提交，由 setup.ps1 生成）
data/           声纹库（不提交，自己 enroll 生成）
runtime/        录音、转写、状态、缓存（不提交）
```

## 许可

MIT，见 [LICENSE](LICENSE)。
