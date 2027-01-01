// claude-ear worker: stdin JSON lines {wav} -> stdout JSON lines {ok,text,sim,owner,ms}
// SenseVoice 转写 + 3D-Speaker 声纹比对（用户 vs 别人的声音/合成音）
const path = require('path');
const fs = require('fs');
const readline = require('readline');
const ROOT = __dirname;
const V = path.join(ROOT, 'vendor');
const sherpa = require(path.join(V, 'node_modules', 'sherpa-onnx-node'));
const base = path.join(V, 'models', 'sensevoice', 'sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17');
const rec = new sherpa.OfflineRecognizer({
  featConfig: { sampleRate: 16000, featureDim: 80 },
  modelConfig: {
    senseVoice: { model: path.join(base, 'model.int8.onnx'), language: 'zh', useInverseTextNorm: true },
    tokens: path.join(base, 'tokens.txt'),
    numThreads: 2,
    provider: 'cpu',
    debug: 0,
  },
});
// 声纹库（用户）
let VP = { threshold: 0.45, speakers: [] };
try {
  const v = JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'voiceprints.json'), 'utf8'));
  VP = { threshold: v.threshold || 0.45, speakers: (v.speakers || []).map((s) => ({ name: s.name, e: Float32Array.from(s.embedding) })) };
} catch (e) {}
let ex = null;
try {
  ex = new sherpa.SpeakerEmbeddingExtractor({ model: path.join(V, 'models', 'speaker', '3dspeaker_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx'), numThreads: 1, debug: false, provider: 'cpu' });
} catch (e) { ex = null; }
function norm(v) { let n = 0; for (const x of v) n += x * x; n = Math.sqrt(n) || 1; const o = new Float32Array(v.length); for (let i = 0; i < v.length; i++) o[i] = v[i] / n; return o; }
function cos(a, b) { const L = Math.min(a.length, b.length); let d = 0, na = 0, nb = 0; for (let i = 0; i < L; i++) { d += a[i] * b[i]; na += a[i] * a[i]; nb += b[i] * b[i]; } return d / Math.sqrt(na * nb + 1e-12); }
function embed(w) { try { const s = ex.createStream(); s.acceptWaveform({ sampleRate: w.sampleRate, samples: w.samples }); s.inputFinished(); if (!ex.isReady(s)) return null; return norm(Float32Array.from(ex.compute(s, false))); } catch (e) { return null; } }
function best(e) { if (!e) return { sim: null, owner: null }; let b = -2; for (const sp of VP.speakers) { const c = cos(e, sp.e); if (c > b) b = c; } if (b === -2) return { sim: null, owner: null }; return { sim: Math.round(b * 1000) / 1000, owner: b >= VP.threshold }; }
process.stdout.write(JSON.stringify({ ready: true, speakers: VP.speakers.map((s) => s.name), threshold: VP.threshold }) + '\n');
const rl = readline.createInterface({ input: process.stdin });
rl.on('line', (line) => {
  if (!line.trim()) return;
  const t0 = Date.now();
  let out = { ok: false };
  try {
    const req = JSON.parse(line);
    const w = sherpa.readWave(req.wav);
    if (req.embed_only) {
      const e = ex ? embed(w) : null;
      out = { ok: !!e, embedding: e ? Array.from(e) : null, ms: Date.now() - t0 };
      process.stdout.write(JSON.stringify(out) + '\n');
      return;
    }
    const sp = ex ? best(embed(w)) : { sim: null, owner: null };
    // 只要不是登记过的声纹（自己的 TTS、电视、别人），就不花转写算力
    if (req.owner_only && VP.speakers.length && sp.owner === false) {
      out = { ok: true, text: '', sim: sp.sim, owner: false, skipped: true, ms: Date.now() - t0 };
    } else {
      const s = rec.createStream();
      s.acceptWaveform({ sampleRate: w.sampleRate, samples: w.samples });
      rec.decode(s);
      const r = rec.getResult(s) || {};
      out = { ok: true, text: String(r.text || '').trim(), sim: sp.sim, owner: sp.owner, ms: Date.now() - t0 };
    }
  } catch (e) {
    out = { ok: false, err: String((e && e.message) || e) };
  }
  process.stdout.write(JSON.stringify(out) + '\n');
});
