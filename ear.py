# -*- coding: utf-8 -*-
"""克劳德的耳朵 claude-ear
- listen  麦克风听写：VAD 切句 -> 本地 SenseVoice 转写 -> runtime/heard.jsonl；不像人话的响动交给音乐识别
- music   听一段声音（默认系统回环 loopback，可 --source mic）并识别：Shazam 指纹 + 系统正在播放（SMTC）+ librosa 特征
- identify <文件>  给已有的音频文件做同样的识别
- sniff   只看系统媒体会话现在在放什么（不录音）
- transcribe <wav> 只转写一个 wav
用法：
  python ear.py listen [--seconds 30] [--device N] [--no-music]
  python ear.py music [--seconds 8] [--source loopback|mic]
  python ear.py identify <音频文件>
  python ear.py sniff
  python ear.py transcribe <wav>
"""
import sys, os, time, json, wave, argparse, subprocess, threading, datetime, re, asyncio, shutil
from pathlib import Path
from collections import deque
import numpy as np

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / "runtime"
CLIPS = RUNTIME / "clips"
RUNTIME.mkdir(parents=True, exist_ok=True)
CLIPS.mkdir(parents=True, exist_ok=True)
HEARD = RUNTIME / "heard.jsonl"
SR = 16000
BLOCK = 480
FRAME = 0.03
MAX_CLIPS_KEEP = 80

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

# ffmpeg：优先环境变量 CLAUDE_EAR_FFMPEG（可执行文件）或 CLAUDE_EAR_FFMPEG_DIR（目录），再找 PATH
_ffdir = os.environ.get("CLAUDE_EAR_FFMPEG_DIR", "")
if _ffdir and os.path.isdir(_ffdir) and _ffdir not in os.environ.get("PATH", ""):
    os.environ["PATH"] = _ffdir + os.pathsep + os.environ.get("PATH", "")


def now_iso():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def ev(obj):
    obj = dict(obj)
    obj["ts"] = now_iso()
    try:
        with open(HEARD, "a", encoding="utf-8") as f:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")
    except Exception as e:
        print("[heard.jsonl err]", repr(e), flush=True)
    return obj


def write_wav(path, x, sr=SR):
    pcm = (np.clip(np.asarray(x, dtype=np.float32), -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def prune_clips():
    try:
        files = sorted(CLIPS.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
        for f in files[MAX_CLIPS_KEEP:]:
            try:
                f.unlink()
            except Exception:
                pass
    except Exception:
        pass


def clean_text(t):
    t = re.sub(r"<\|[^|]*\|>", "", str(t or ""))
    t = re.sub(r"\s+", " ", t).strip()
    return t


def has_word(t):
    return bool(re.search(r"[0-9A-Za-z\u4e00-\u9fff]", t or ""))


class AsrWorker:
    """常驻 node 进程，SenseVoice 只加载一次。"""

    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()

    def start(self):
        flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        self.proc = subprocess.Popen(
            ["node", str(ROOT / "asr.js")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", bufsize=1, creationflags=flags,
        )
        # wait for ready
        t0 = time.time()
        while time.time() - t0 < 30:
            line = self.proc.stdout.readline()
            if not line:
                break
            try:
                j = json.loads(line)
                if j.get("ready"):
                    return True
            except Exception:
                continue
        raise RuntimeError("asr worker not ready")

    def transcribe(self, wav_path, owner_only=False, embed_only=False):
        with self.lock:
            req = {"wav": str(wav_path)}
            if owner_only:
                req["owner_only"] = True
            if embed_only:
                req["embed_only"] = True
            self.proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
            self.proc.stdin.flush()
            while True:
                line = self.proc.stdout.readline()
                if not line:
                    return {"ok": False, "err": "worker closed"}
                line = line.strip()
                if not line:
                    continue
                try:
                    j = json.loads(line)
                except Exception:
                    continue  # native logs
                if "ok" in j:
                    return j

    def stop(self):
        try:
            if self.proc and self.proc.poll() is None:
                self.proc.terminate()
        except Exception:
            pass


def analyze_audio(path):
    """librosa 粗判是不是音乐 + 基本特征。"""
    try:
        import librosa
    except Exception as e:
        return {"error": "librosa: " + repr(e)[:80]}
    try:
        y, sr = librosa.load(str(path), sr=22050, mono=True, duration=45)
    except Exception as e:
        return {"error": repr(e)[:120]}
    dur = len(y) / float(sr)
    if dur < 0.3:
        return {"dur": round(dur, 2), "music_like": False}
    rms = float(np.sqrt(np.mean(np.square(y))))
    if rms < 1e-4:
        return {"dur": round(dur, 1), "rms": 0.0, "music_like": False}
    try:
        h, p = librosa.effects.hpss(y)
        he = float(np.sqrt(np.mean(np.square(h))))
        pe = float(np.sqrt(np.mean(np.square(p))))
        harm_ratio = he / (he + pe + 1e-9)
    except Exception:
        harm_ratio = 0.0
    try:
        flat = float(np.mean(librosa.feature.spectral_flatness(y=y)))
        cent = float(np.mean(librosa.feature.spectral_centroid(y=y, sr=sr)))
    except Exception:
        flat, cent = 0.0, 0.0
    tempo = 0.0
    try:
        tempo = float(np.atleast_1d(librosa.feature.rhythm.tempo(y=y, sr=sr))[0])
    except Exception:
        pass
    music_like = bool(dur >= 1.0 and harm_ratio >= 0.55 and flat < 0.12)
    return {
        "dur": round(dur, 1), "rms": round(rms, 4), "harmonic_ratio": round(harm_ratio, 3),
        "flatness": round(flat, 4), "centroid": round(cent, 0), "tempo": round(tempo, 1),
        "music_like": music_like,
    }


def now_playing():
    """系统媒体会话（网易云 / QQ音乐 / 浏览器视频等）。"""
    try:
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Mgr

        async def go():
            m = await Mgr.request_async()
            out = []
            for s in m.get_sessions():
                try:
                    p = await s.try_get_media_properties_async()
                    info = s.get_playback_info()
                    st = int(info.playback_status)
                    out.append({
                        "app": s.source_app_user_model_id, "title": p.title, "artist": p.artist,
                        "album": p.album_title, "status": {0: "closed", 1: "opened", 2: "changing", 3: "paused", 4: "playing", 5: "stopped"}.get(st, str(st)),
                    })
                except Exception:
                    continue
            return out

        return asyncio.run(go())
    except Exception as e:
        return [{"error": repr(e)[:100]}]


def shazam_identify(path, timeout=20):
    try:
        from shazamio import Shazam
    except Exception as e:
        return {"error": "shazamio missing: " + repr(e)[:80]}

    async def go():
        sh = Shazam()
        try:
            out = await asyncio.wait_for(sh.recognize(str(path)), timeout=timeout)
            tr = out.get("track") or {}
            if not tr:
                return {"matched": False}
            return {"matched": True, "title": tr.get("title"), "artist": tr.get("subtitle"),
                    "genres": tr.get("genres"), "matches": len(out.get("matches", []))}
        except asyncio.TimeoutError:
            return {"matched": False, "error": "timeout"}
        except Exception as e:
            return {"matched": False, "error": repr(e)[:120]}
        finally:
            try:
                await sh.close()
            except Exception:
                pass

    try:
        return asyncio.run(go())
    except Exception as e:
        return {"matched": False, "error": repr(e)[:120]}


def identify_and_log(path, source="music", info=None, dur=None):
    sh = shazam_identify(path)
    res = {"via": None, "title": None, "artist": None}
    if sh.get("matched") and sh.get("title"):
        res = {"via": "shazam", "title": sh.get("title"), "artist": sh.get("artist")}
    else:
        try:
            playing = [x for x in now_playing() if x.get("title") and x.get("status") == "playing"]
        except Exception:
            playing = []
        if playing:
            p = playing[0]
            res = {"via": "smtc", "title": p.get("title"), "artist": p.get("artist"), "app": p.get("app")}
    e = ev({"kind": "music", "source": source, "identify": res, "shazam": sh, "features": info or {}, "dur": dur})
    if res.get("title"):
        print(f'HEARD_MUSIC> {res["title"]} — {res.get("artist") or "?"}（{res["via"]}）', flush=True)
    else:
        print(f"HEARD_MUSIC> 像音乐，但没认出来（features={json.dumps(info or {}, ensure_ascii=False)}）", flush=True)
    return e


def cmd_listen(args):
    import sounddevice as sd
    asr = AsrWorker()
    asr.start()
    dev = args.device if args.device is not None else None
    t_start = time.time()
    deadline = None if not args.seconds else t_start + args.seconds
    pre = deque(maxlen=15)
    calib = []
    floor = 0.008
    calib_done = False
    state = "idle"
    buf = []
    sil = 0.0
    spk = 0.0
    heard_n = 0
    music_n = 0
    last_status = 0.0
    print(f"EAR_LISTEN device={dev if dev is not None else sd.default.device[0]} seconds={args.seconds or 'until Ctrl+C'}", flush=True)

    def handle_clip(x):
        nonlocal heard_n, music_n
        dur = len(x) / float(SR)
        if dur < 0.22:
            return
        fn = CLIPS / f"speech_{time.strftime('%H%M%S')}_{int(time.time() * 1000) % 1000:03d}.wav"
        write_wav(fn, x)
        res = asr.transcribe(str(fn), owner_only=args.owner_only)
        if args.owner_only and res.get("owner") is False:
            return  # 只认殿下：自己的朗读声/电视/别人都被挡掉
        text = clean_text(res.get("text", ""))
        if text and has_word(text):
            heard_n += 1
            ev({"kind": "speech", "text": text, "dur": round(dur, 1), "wav": str(fn)})
            play_cue("heard")
            print(f"HEARD> {text}", flush=True)
            prune_clips()
            return
        if not args.no_music:
            info = analyze_audio(fn)
            if info.get("music_like") or (info.get("harmonic_ratio", 0) > 0.6 and dur >= 1.5):
                music_n += 1
                identify_and_log(str(fn), source="mic", info=info, dur=round(dur, 1))

    try:
        with sd.InputStream(samplerate=SR, channels=1, dtype="float32", blocksize=BLOCK, device=dev) as st:
            while True:
                if deadline and time.time() >= deadline:
                    break
                data, _ = st.read(BLOCK)
                x = data.reshape(-1).astype(np.float32)
                if (RUNTIME / "mute.flag").exists():
                    if state != "idle":
                        state = "idle"
                        buf = []
                        sil = 0.0
                        spk = 0.0
                        pre.clear()
                    continue
                if not calib_done:
                    calib.append(float(np.sqrt(np.mean(x * x))))
                    if len(calib) >= 20:
                        floor = max(float(np.median(calib)), 0.003)
                        calib_done = True
                        print(f"EAR_CALIB floor={floor:.4f} thr={max(floor * 3.0, 0.016):.4f}", flush=True)
                    continue
                r = float(np.sqrt(np.mean(x * x)))
                if r < floor * 2.0:
                    floor = floor * 0.995 + r * 0.005
                thr_on = max(floor * 3.0, 0.016)
                thr_off = max(floor * 1.7, 0.010)
                if state == "idle":
                    pre.append(x)
                    if r > thr_on:
                        spk += FRAME
                        if spk >= 0.06:
                            state = "speech"
                            buf = list(pre)
                            sil = 0.0
                            spk = 0.0
                            pre.clear()
                    else:
                        spk = 0.0
                else:
                    buf.append(x)
                    if r > thr_off:
                        sil = 0.0
                    else:
                        sil += FRAME
                    dur = len(buf) * FRAME
                    if sil >= 0.8 or dur >= 12.0:
                        clip = np.concatenate(buf)
                        state = "idle"
                        buf = []
                        sil = 0.0
                        pre.clear()
                        handle_clip(clip)
                tnow = time.time()
                if tnow - last_status >= 0.5:
                    last_status = tnow
                    try:
                        (RUNTIME / "status.json").write_text(json.dumps({
                            "t": round(tnow, 1), "state": state if calib_done else "calib", "floor": round(floor, 4),
                            "heard": heard_n, "music": music_n, "until": deadline,
                        }, ensure_ascii=False), encoding="utf-8")
                    except Exception:
                        pass
    except KeyboardInterrupt:
        pass
    finally:
        asr.stop()
    print(f"EAR_DONE heard={heard_n} music={music_n}", flush=True)


def record_loopback(seconds, out_path):
    import soundcard as sc
    import soundfile as sf
    spk = sc.default_speaker()
    mic = sc.get_microphone(id=str(spk.name), include_loopback=True)
    sr = 44100
    with mic.recorder(samplerate=sr, channels=2) as rec:
        data = rec.record(numframes=int(sr * seconds))
    sf.write(str(out_path), data, sr)
    return out_path


def record_mic(seconds, out_path, device=None):
    import sounddevice as sd
    frames = []
    with sd.InputStream(samplerate=SR, channels=1, dtype="float32", blocksize=BLOCK, device=device) as st:
        for _ in range(int(seconds * SR / BLOCK)):
            data, _ = st.read(BLOCK)
            frames.append(data.reshape(-1).astype(np.float32))
    write_wav(out_path, np.concatenate(frames)) if frames else None
    return out_path


def cmd_music(args):
    seconds = float(args.seconds or 8)
    ts = time.strftime("%H%M%S")
    out = CLIPS / f"music_{ts}.wav"
    got = None
    if args.source == "loopback":
        try:
            got = record_loopback(seconds, out)
        except Exception as e:
            print(f"[loopback failed: {repr(e)[:120]}] 退回麦克风采集", flush=True)
    if got is None:
        try:
            got = record_mic(seconds, out, device=args.device)
        except Exception as e:
            print("REC_FAIL", repr(e), flush=True)
            return
    info = analyze_audio(got)
    identify_and_log(str(got), source=args.source if got else "mic", info=info, dur=seconds)
    print(json.dumps({"wav": str(got), "features": info}, ensure_ascii=False), flush=True)


def cmd_identify(args):
    p = args.file
    if not os.path.exists(p):
        print("文件不存在:", p)
        return
    info = analyze_audio(p)
    e = identify_and_log(p, source="file", info=info, dur=info.get("dur"))
    print(json.dumps(e, ensure_ascii=False), flush=True)


def cmd_sniff(args):
    nps = now_playing()
    print(json.dumps(nps, ensure_ascii=False), flush=True)
    for x in nps:
        if x.get("title"):
            print(f'NOW_PLAYING> {x.get("title")} — {x.get("artist") or "?"} [{x.get("app")}, {x.get("status")}]', flush=True)
    if not any(x.get("title") for x in nps):
        print("NOW_PLAYING> （没有正在播放的媒体会话）", flush=True)


def cmd_transcribe(args):
    p = args.file
    if not os.path.exists(p):
        print("文件不存在:", p)
        return
    asr = AsrWorker()
    asr.start()
    try:
        t0 = time.time()
        r = asr.transcribe(p)
        print(clean_text(r.get("text", "")), flush=True)
        print(f"(ms={int((time.time() - t0) * 1000)} ok={r.get('ok')})", flush=True)
    finally:
        asr.stop()


def cmd_enroll(args):
    """录入声纹：python ear.py enroll <名字> <wav1> [wav2 ...]（16k 单声道 wav，1–3 段）。"""
    import math
    asr = AsrWorker()
    asr.start()
    try:
        vecs = []
        for w in args.wavs:
            r = asr.transcribe(w, embed_only=True)
            e = r.get("embedding")
            if not e:
                print("ENROLL_FAIL 读不了声纹:", w, flush=True)
                return
            n = math.sqrt(sum(x * x for x in e)) or 1.0
            vecs.append([x / n for x in e])
    finally:
        asr.stop()
    if len(vecs) == 1:
        avg = vecs[0]
    else:
        avg = [sum(v[i] for v in vecs) / len(vecs) for i in range(len(vecs[0]))]
    n = math.sqrt(sum(x * x for x in avg)) or 1.0
    avg = [round(x / n, 6) for x in avg]
    vp_path = ROOT / "data" / "voiceprints.json"
    vp_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        vp = json.loads(vp_path.read_text(encoding="utf-8"))
    except Exception:
        vp = {"threshold": 0.45, "speakers": []}
    vp.setdefault("threshold", 0.45)
    vp["speakers"] = [s for s in vp.get("speakers", []) if s.get("name") != args.name]
    vp["speakers"].append({"name": args.name, "embedding": avg})
    vp_path.write_text(json.dumps(vp, ensure_ascii=False), encoding="utf-8")
    print(f"ENROLLED {args.name} clips={len(vecs)} dim={len(avg)}", flush=True)


def cmd_devices(args):
    import sounddevice as sd
    print("default input:", sd.default.device)
    for i, d in enumerate(sd.query_devices()):
        if d.get("max_input_channels", 0) > 0:
            print(i, d["name"], "in", d["max_input_channels"], "sr", d.get("default_samplerate"))


def cmd_look(args):
    """眼睛①：截一张屏，存 runtime/screen_eye.png。"""
    from PIL import ImageGrab
    out = RUNTIME / "screen_eye.png"
    im = ImageGrab.grab()
    im.save(str(out))
    print(json.dumps({"ok": True, "path": str(out), "size": list(im.size)}, ensure_ascii=False), flush=True)


def cmd_cam(args):
    """眼睛②：摄像头抓一帧，存 runtime/cam_eye.jpg。"""
    import cv2
    cap = cv2.VideoCapture(args.index, cv2.CAP_DSHOW)
    if not cap.isOpened():
        print(json.dumps({"ok": False, "error": "camera not opened"}, ensure_ascii=False), flush=True)
        return
    if args.width:
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, int(args.width * 0.75))
    frame = None
    for _ in range(12):
        ok, f = cap.read()
        if ok and f is not None:
            frame = f
        time.sleep(0.08)
    cap.release()
    if frame is None:
        print(json.dumps({"ok": False, "error": "no frame"}, ensure_ascii=False), flush=True)
        return
    out = RUNTIME / "cam_eye.jpg"
    cv2.imwrite(str(out), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    print(json.dumps({"ok": True, "path": str(out), "shape": list(frame.shape)}, ensure_ascii=False), flush=True)


# ---------------- 会话调用层：on / off / status / wait / pending / heard / ack / say ----------------
PTR_FILE = RUNTIME / "watch_ptr.txt"
PID_FILE = RUNTIME / "daemon.pid"
FF_EXE = os.environ.get("CLAUDE_EAR_FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"


def speech_events():
    try:
        return [json.loads(l) for l in open(HEARD, encoding="utf-8") if '"kind": "speech"' in l]
    except FileNotFoundError:
        return []


def read_ptr():
    try:
        return int(PTR_FILE.read_text(encoding="utf-8").strip())
    except Exception:
        return 0


def write_ptr(n):
    PTR_FILE.write_text(str(int(n)), encoding="utf-8")


def pid_alive(pid):
    try:
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
        if h:
            code = ctypes.c_ulong(0)
            ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            ctypes.windll.kernel32.CloseHandle(h)
            return code.value == 259  # STILL_ACTIVE
        return False
    except Exception:
        return False


def daemon_pid():
    try:
        pid = int(PID_FILE.read_text(encoding="utf-8").strip())
        if pid_alive(pid):
            return pid
    except Exception:
        pass
    return None


def cmd_on(args):
    pid = daemon_pid()
    if pid:
        print(f"ALREADY_RUNNING pid={pid}", flush=True)
        return
    logf = open(RUNTIME / "daemon.log", "a", encoding="utf-8")
    flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    p = subprocess.Popen([sys.executable, str(ROOT / "ear.py"), "listen", "--owner-only"], cwd=str(ROOT),
                         stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=flags, close_fds=True)
    PID_FILE.write_text(str(p.pid), encoding="utf-8")
    time.sleep(1.5)
    ok = pid_alive(p.pid)
    print(f"ON pid={p.pid} ok={ok}", flush=True)


def cmd_off(args):
    pid = daemon_pid()
    if not pid:
        try:
            PID_FILE.unlink()
        except Exception:
            pass
        print("NOT_RUNNING", flush=True)
        return
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    try:
        PID_FILE.unlink()
    except Exception:
        pass
    print(f"OFF pid={pid}", flush=True)


def cmd_status(args):
    pid = daemon_pid()
    st = None
    try:
        st = json.loads((RUNTIME / "status.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    fresh = bool(st and (time.time() - float(st.get("t", 0)) < 3))
    evs = speech_events()
    out = {"running": bool(pid), "pid": pid, "alive": fresh, "status": st,
           "speech_total": len(evs), "ptr": read_ptr(), "pending": max(0, len(evs) - read_ptr())}
    print(json.dumps(out, ensure_ascii=False), flush=True)


def cmd_heard(args):
    evs = speech_events()
    sel = evs[-args.tail:] if args.tail else evs
    for e in sel:
        print(f'{e.get("ts")} | {e.get("text")}', flush=True)
    if not sel:
        print("(no speech yet)", flush=True)


def cmd_pending(args):
    evs = speech_events()
    ptr = read_ptr()
    new = evs[ptr:]
    for e in new:
        print(f'NEW_SPEECH: {e.get("ts")} | {e.get("text")}', flush=True)
    print(f"PENDING {len(new)}", flush=True)


def cmd_ack(args):
    n = len(speech_events())
    write_ptr(n)
    print(f"ACK {n}", flush=True)


def cmd_clear(args):
    """清掉录音片段、转写记录、提示音缓存和指针（保留声纹库 data/voiceprints.json）。"""
    n = 0
    try:
        for f in CLIPS.glob("*.wav"):
            try:
                f.unlink()
                n += 1
            except Exception:
                pass
    except Exception:
        pass
    for p in (HEARD, PTR_FILE, RUNTIME / "status.json", RUNTIME / "daemon.log"):
        try:
            if p.exists():
                p.unlink()
        except Exception:
            pass
    print(f"CLEARED clips={n} (voiceprints kept)", flush=True)


def cmd_wait(args):
    deadline = None if not args.seconds else time.time() + args.seconds
    while True:
        evs = speech_events()
        ptr = read_ptr()
        if len(evs) > ptr:
            try:
                age = time.time() - HEARD.stat().st_mtime
            except Exception:
                age = 999
            if age >= args.grace:
                for e in evs[ptr:]:
                    print(f'NEW_SPEECH: {e.get("ts")} | {e.get("text")}', flush=True)
                write_ptr(len(evs))
                return
        if deadline and time.time() >= deadline:
            print("WAIT_TIMEOUT", flush=True)
            return
        time.sleep(0.35)


def _make_cue(kind):
    """清脆提示音：heard=听到殿下的话（上行两音，叮-铃）；done=回话说完（下行两音，铃-咚）。"""
    p = RUNTIME / f"cue_{kind}.wav"
    if p.exists():
        return p
    sr = 24000
    if kind == "heard":
        notes = [(880.0, 0.07), (1318.5, 0.11)]
        amp = 0.36
    elif kind == "done":
        notes = [(1318.5, 0.06), (784.0, 0.14)]
        amp = 0.28
    else:
        notes = [(1000.0, 0.08)]
        amp = 0.30
    chunks = []
    for f, d in notes:
        n = int(sr * d)
        t = np.arange(n) / float(sr)
        env = np.minimum(1.0, t / 0.005) * np.exp(-t * 7.0)
        s = (np.sin(2 * np.pi * f * t) + 0.22 * np.sin(2 * np.pi * 2 * f * t)) * env
        chunks.append(s)
        chunks.append(np.zeros(int(sr * 0.018), dtype=np.float64))
    x = np.concatenate(chunks)
    pcm = (np.clip(x * amp, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return p


def play_cue(kind, blocking=False):
    try:
        import winsound
        flags = winsound.SND_FILENAME | (0 if blocking else winsound.SND_ASYNC)
        winsound.PlaySound(str(_make_cue(kind)), flags)
    except Exception:
        pass


def speak_text(text, voice="zh-CN-XiaoxiaoNeural", rate="+0%", vol="0.7", cue=True):
    import uuid
    import edge_tts

    async def go(mp3):
        await edge_tts.Communicate(text, voice, rate=rate).save(str(mp3))

    tag = uuid.uuid4().hex[:6]
    mp3 = RUNTIME / f"say-{tag}.mp3"
    wav = RUNTIME / f"say-{tag}.wav"
    ok = False
    for _ in range(2):
        try:
            asyncio.run(go(mp3))
            if mp3.exists() and mp3.stat().st_size > 500:
                ok = True
                break
        except Exception:
            time.sleep(0.15)
    if ok:
        r = subprocess.run([FF_EXE, "-hide_banner", "-loglevel", "error", "-y", "-i", str(mp3), "-acodec", "pcm_s16le",
                            "-ar", "24000", "-ac", "1", "-af", f"volume={vol}", str(wav)], capture_output=True)
        ok = r.returncode == 0 and wav.exists()
    if ok:
        import winsound
        winsound.PlaySound(str(wav), winsound.SND_FILENAME)
        if cue:
            play_cue("done", blocking=True)
        print("SAY_OK", flush=True)
    else:
        print("SAY_FAIL", flush=True)
    for p in (mp3, wav):
        try:
            p.unlink()
        except Exception:
            pass
    return ok


def cmd_say(args):
    if args.stdin:
        text = sys.stdin.buffer.read().decode("utf-8", "replace").strip()
    else:
        text = " ".join(args.text).strip()
    if not text:
        print("EMPTY", flush=True)
        return
    if args.bg:
        # 放到后台朗读，立刻返回，不耽误干活
        flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0
        cmd = [sys.executable, str(ROOT / "ear.py"), "say", "--voice", args.voice, "--rate", args.rate,
               "--vol", args.vol]
        if not args.cue:
            cmd.append("--no-cue")
        cmd += ["--", text]
        subprocess.Popen(cmd, creationflags=flags, close_fds=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        print("SAY_BG", flush=True)
        return
    speak_text(text, args.voice, args.rate, args.vol, cue=args.cue)


def main():
    ap = argparse.ArgumentParser(description="克劳德的耳朵 / 嘴 / 眼睛（claude-ear）")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("listen"); p.add_argument("--seconds", type=float, default=0); p.add_argument("--device", type=int, default=None); p.add_argument("--no-music", action="store_true"); p.add_argument("--owner-only", action="store_true")
    p = sub.add_parser("music"); p.add_argument("--seconds", type=float, default=8); p.add_argument("--source", choices=["loopback", "mic"], default="loopback"); p.add_argument("--device", type=int, default=None)
    p = sub.add_parser("identify"); p.add_argument("file")
    p = sub.add_parser("transcribe"); p.add_argument("file")
    p = sub.add_parser("enroll"); p.add_argument("name"); p.add_argument("wavs", nargs="+")
    sub.add_parser("sniff")
    sub.add_parser("devices")
    p = sub.add_parser("look")
    p = sub.add_parser("cam"); p.add_argument("--index", type=int, default=0); p.add_argument("--width", type=int, default=640)
    sub.add_parser("on")
    sub.add_parser("off")
    sub.add_parser("status")
    p = sub.add_parser("heard"); p.add_argument("--tail", type=int, default=5)
    sub.add_parser("pending")
    sub.add_parser("ack")
    sub.add_parser("clear")
    p = sub.add_parser("wait"); p.add_argument("--seconds", type=float, default=0); p.add_argument("--grace", type=float, default=2.2)
    p = sub.add_parser("say"); p.add_argument("text", nargs="*"); p.add_argument("--stdin", action="store_true"); p.add_argument("--bg", action="store_true"); p.add_argument("--voice", default="zh-CN-XiaoxiaoNeural"); p.add_argument("--rate", default="+0%"); p.add_argument("--vol", default="0.7"); p.add_argument("--no-cue", dest="cue", action="store_false", default=True)
    a = ap.parse_args()
    table = {
        "listen": cmd_listen, "music": cmd_music, "identify": cmd_identify, "transcribe": cmd_transcribe, "enroll": cmd_enroll,
        "sniff": cmd_sniff, "devices": cmd_devices, "look": cmd_look, "cam": cmd_cam,
        "on": cmd_on, "off": cmd_off, "status": cmd_status, "heard": cmd_heard,
        "pending": cmd_pending, "ack": cmd_ack, "wait": cmd_wait, "say": cmd_say, "clear": cmd_clear,
    }
    fn = table.get(a.cmd)
    if fn:
        fn(a)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
