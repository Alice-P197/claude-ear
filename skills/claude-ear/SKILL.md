---
name: claude-ear
description: 克劳德的耳朵、嘴和眼睛（claude-ear）：边语音通话边干活。用户说「打个电话」「语音聊」「听我说」「念出来」「看看屏幕」「看看摄像头」「听一下在放什么歌」时使用。一条命令 claude-ear：常驻耳朵只认殿下声纹（TTS 回声自动排除），wait 后台等新话，say 朗读回复。
---

# claude-ear：一边打电话，一边工作

工具位置：`D:\work\scripts\longterm\tools\claude-ear\ear.py`；命令 `claude-ear`（`C:\Users\Fischer\dev\bin\claude-ear.cmd`）。
全机所有 Claude 会话共用同一副耳朵（常驻后台进程）和同一份转写记录 `runtime\heard.jsonl`。

## 一通电话怎么开（任何 Claude 会话照做）

1. `claude-ear on` —— 打开常驻耳朵（只认殿下声纹；已在跑会显示 ALREADY_RUNNING）。
2. `claude-ear wait` —— **放到后台跑**（Claude Code 用 run_in_background）。它一直等到殿下说了新话，打印 `NEW_SPEECH: 时间 | 文字` 后退出，并把已读指针向前推（不会重复报同一句）。
3. 被通知后：读输出里的句子 → 该干活干活 → 回复用 `claude-ear say "要说的话"`（或 `printf '%s' "..." | claude-ear say --stdin --bg`）朗读出来。**加 `--bg` 就是后台朗读、立刻返回，不耽误手里的活。**
4. 马上再起一个后台 `claude-ear wait`。中间可以继续干活；殿下说话时耳朵一直听着，话都在队列里，不会丢。

## 规则

- 只认殿下的话（3D-Speaker 声纹，阈值 0.45）；自己的 TTS 声纹约 0.09 会被自动排除，所以朗读时不用关耳朵。
- 干活时也让一个 `wait` 一直挂在后台、回话用 `say --bg`：说话和手头的工作互不耽误，新话进队列不丢。
- 通话中接到的新任务 / 补充：先短回一句收到，把它并进当前任务队列，在合适节点做；长任务的关键节点（做完了什么、卡在哪、下一步）主动用 `claude-ear say --bg "进度一句"` 播报，别让殿下干等。
- `wait` 会等 2.2 秒把连着说的几句一起收进来（`--grace` 可调）；`--seconds N` 给等待设超时。若上次没回完就来新的话，`wait` 会立刻把未读的（pending）全部打印出来。
- 殿下说「挂断 / 结束对话 / 停止对话 / 退出」：回一句短的，然后 `claude-ear off`。
- 回复会被朗读：口语、短句，不要 Markdown、列表、表情。
- 提示音：耳朵听到殿下的话会响一声清脆的「叮铃」（上行两音）；每句 `say` 朗读结束会响一声「铃咚」（下行两音），加 `--no-cue` 可关。殿下据此知道「在听/答完了」。
- 不接任何额外的 API：除了本机转写/声纹和 edge-tts 朗读，回复内容由当前 Claude 会话本人想、本人写。

## 其它命令

- `claude-ear say "文字"` 朗读（edge-tts 晓晓；`--voice` `--rate` `--vol` 可调）。
- `claude-ear look` 截屏到 `runtime\screen_eye.png`；`claude-ear cam` 摄像头抓帧到 `runtime\cam_eye.jpg`（`--width 640`）。
- `claude-ear music [--seconds 8] [--source loopback|mic]` 听声音：Shazam 认歌 + 系统正在播放（SMTC）+ librosa 特征。
- `claude-ear sniff` 只看系统媒体在放什么；`identify <文件>` 认一个音频文件。
- `claude-ear transcribe <wav>` 转写；`heard --tail N` 看最近听到的话；`pending` 看未读；`ack` 把未读标成已读。
- `claude-ear status` 看状态；`off` 关掉。

## 说明

- 语音转写（SenseVoice）、声纹（3D-Speaker）、VAD 全在本机；朗读用 edge-tts（联网）。
- 录音存 `runtime\clips`（只留最近 80 段）；转写记录 `runtime\heard.jsonl`；已读指针 `runtime\watch_ptr.txt`。
- 工具自带 vendor（SenseVoice 模型 + sherpa 运行时 + 声纹模型），不依赖别的项目。
