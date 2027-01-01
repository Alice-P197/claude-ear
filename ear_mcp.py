# -*- coding: utf-8 -*-
"""claude-ear MCP 服务（stdio，最小实现，零第三方依赖）
让任何认 MCP 的客户端（Claude Desktop / Claude Code / Codex / DSH / Antigravity…）都能「打个电话」：
ear_on → ear_wait（等主人说话，返回新话文字）→ 自己回话 → ear_say（朗读）→ 再 ear_wait。
stdout 只走 JSON-RPC（一行一条），日志走 stderr。
"""
import sys, os, json, subprocess

ROOT = os.path.dirname(os.path.abspath(__file__))
EAR = os.path.join(ROOT, "ear.py")
SERVER = {"name": "claude-ear", "version": "1.0.0"}
PROTO_DEFAULT = "2025-06-18"

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
sys.stderr.reconfigure(encoding="utf-8", line_buffering=True)

TOOLS = [
    {"name": "ear_on", "description": "打开常驻耳朵（后台进程，只认主人声纹；自动排除 TTS 回声）。已在跑会返回 ALREADY_RUNNING。",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "ear_off", "description": "挂断：关闭常驻耳朵。",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "ear_status", "description": "查看耳朵状态（是否在跑、pid、心跳、已听条数、未读条数）。",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "ear_wait", "description": "等主人说新的话（阻塞）。有新话时返回 NEW_SPEECH: 时间 | 文字，并把已读指针前移。适合放后台等；拿到就回话，然后用 ear_say 朗读，再继续 ear_wait。",
     "inputSchema": {"type": "object", "properties": {"seconds": {"type": "number", "description": "超时秒数，默认 900；0 表示一直等"}, "grace": {"type": "number", "description": "收尾等待秒数（合并连着说的几句），默认 2.2"}}}},
    {"name": "ear_say", "description": "用声音把文字说出来（edge-tts 中文女声晓晓；说前不响、说完响一声提示音）。bg=true 时后台朗读立即返回。",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}, "bg": {"type": "boolean"}}, "required": ["text"]}},
    {"name": "ear_heard", "description": "看最近听到的几句话。", "inputSchema": {"type": "object", "properties": {"tail": {"type": "integer", "default": 5}}}},
    {"name": "ear_pending", "description": "看还没读过的话（不推进已读指针）。", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "ear_ack", "description": "把当前所有已听到的话标成已读。", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "ear_look", "description": "截一张全屏，保存到 runtime/screen_eye.png，返回路径与分辨率。用读图工具查看。",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "ear_cam", "description": "用摄像头抓一帧，保存到 runtime/cam_eye.jpg，返回路径与尺寸。",
     "inputSchema": {"type": "object", "properties": {"width": {"type": "integer", "default": 640}}}},
    {"name": "ear_music", "description": "听一段声音并识别：Shazam 指纹认歌 + 系统媒体会话（SMTC）正在播放 + librosa 特征。默认录系统回环（电脑正在放的声音）8 秒。",
     "inputSchema": {"type": "object", "properties": {"seconds": {"type": "number", "default": 8}, "source": {"type": "string", "enum": ["loopback", "mic"], "default": "loopback"}}}},
    {"name": "ear_sniff", "description": "只看系统媒体会话现在在放什么（不录音）。",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "ear_transcribe", "description": "转写一个本地 wav 文件（16k 单声道，SenseVoice 本地）。",
     "inputSchema": {"type": "object", "properties": {"wav": {"type": "string"}}, "required": ["wav"]}},
    {"name": "ear_clear", "description": "清掉所有录音片段和转写记录（保留声纹库）。",
     "inputSchema": {"type": "object", "properties": {}}},
]


def run_ear(args, timeout=3600):
    try:
        p = subprocess.run([sys.executable, EAR] + args, capture_output=True, timeout=timeout)
        out = (p.stdout or b"").decode("utf-8", "replace").strip()
        err = (p.stderr or b"").decode("utf-8", "replace").strip()
        text = out if out else (err or f"(exit {p.returncode})")
        return text[:20000]
    except subprocess.TimeoutExpired:
        return "TIMEOUT"
    except Exception as e:
        return "ERROR: " + repr(e)[:200]


def call_tool(name, a):
    a = a or {}
    if name == "ear_on":
        return run_ear(["on"], 60)
    if name == "ear_off":
        return run_ear(["off"], 60)
    if name == "ear_status":
        return run_ear(["status"], 30)
    if name == "ear_wait":
        return run_ear(["wait", "--seconds", str(a.get("seconds", 900)), "--grace", str(a.get("grace", 2.2))], 7200)
    if name == "ear_say":
        text = str(a.get("text", ""))
        args = ["say"]
        if a.get("bg"):
            args.append("--bg")
        if a.get("noCue"):
            args.append("--no-cue")
        args += ["--", text]
        return run_ear(args, 300)
    if name == "ear_heard":
        return run_ear(["heard", "--tail", str(a.get("tail", 5))], 30)
    if name == "ear_pending":
        return run_ear(["pending"], 30)
    if name == "ear_ack":
        return run_ear(["ack"], 30)
    if name == "ear_look":
        return run_ear(["look"], 30)
    if name == "ear_cam":
        return run_ear(["cam", "--width", str(a.get("width", 640))], 60)
    if name == "ear_music":
        return run_ear(["music", "--seconds", str(a.get("seconds", 8)), "--source", str(a.get("source", "loopback"))], 120)
    if name == "ear_sniff":
        return run_ear(["sniff"], 30)
    if name == "ear_transcribe":
        return run_ear(["transcribe", str(a.get("wav", ""))], 120)
    if name == "ear_clear":
        return run_ear(["clear"], 30)
    return "UNKNOWN_TOOL " + str(name)


def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle(msg):
    mid = msg.get("id")
    method = msg.get("method")
    params = msg.get("params") or {}
    if method == "initialize":
        pv = params.get("protocolVersion") or PROTO_DEFAULT
        send({"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": pv, "capabilities": {"tools": {"listChanged": False}}, "serverInfo": SERVER}})
    elif method == "notifications/initialized" or mid is None:
        return
    elif method == "ping":
        send({"jsonrpc": "2.0", "id": mid, "result": {}})
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
    elif method == "tools/call":
        name = params.get("name")
        text = call_tool(name, params.get("arguments") or {})
        send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}], "isError": False}})
    else:
        send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "Method not found: " + str(method)}})


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        try:
            handle(msg)
        except Exception as e:
            if msg.get("id") is not None:
                send({"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32603, "message": repr(e)[:200]}})


if __name__ == "__main__":
    main()
