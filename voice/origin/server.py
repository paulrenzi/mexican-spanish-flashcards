"""Speech-to-text and translation origin for voice dictation.

POST /stt?lang=es|en  body = the browser's own recording (mp4/webm/wav; ffmpeg decodes it)  ->  {"text": "...", "ms": 123}
POST /translate  {"text": "...", "from": "en"|"es", "me": "m"|"f"|"", "ctx": [{"from","text","out"}]}  ->  {"text": "...", "ms": 1234}
                 me = the app owner's gender, ctx = the last few turns (prompt.py builds the request)
Header X-Origin-Secret must match ORIGIN_SECRET. Only the Cloudflare Worker knows it.

Speech-to-text is NVIDIA Parakeet TDT 0.6B v3 (CC-BY-4.0, int8 ONNX via onnx-asr) on this box's CPU:
free, no quota, ~0.08 s per second of audio. It beat Google and Whisper turbo on the 60-clip Mexican
Spanish set (content WER 8.2% vs 8.8%, tools/voice-eval). It detects the language itself; `lang` is logged only.

Every translation is one `claude -p --model opus --effort low` call on the Max plan login,
with every ANTHROPIC_* variable stripped from the child env so the paid API can never be used.
The en->es prompt is the one measured in tools/voice-eval/mt_workers_llm_v2.py (step0, §3b).
"""
import hmac, json, os, pathlib, subprocess, tempfile, threading, time

import numpy as np
import onnx_asr
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from prompt import SYS, build, fix_places

HERE = pathlib.Path(__file__).resolve().parent
SECRET = os.environ.get("ORIGIN_SECRET", "")
PORT = int(os.environ.get("PORT", "8791"))
MAX_CHARS = 400
SLOTS = threading.BoundedSemaphore(int(os.environ.get("SLOTS", "2")))
ENV = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
ENV.pop("ORIGIN_SECRET", None)
MAX_AUDIO = 1_000_000  # ~30 s of 16 kHz mono 16-bit WAV; a phone's AAC is far smaller
EMPTY_DIR = pathlib.Path("/tmp/mx-voice-empty")  # clips that came back blank, kept for diagnosis (last 20)
ASR = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3", quantization="int8")
ASR_LOCK = threading.Lock()  # one transcription at a time keeps all 4 cores on it

def decode(data):
    """Any browser recording -> 16 kHz mono float32. Decoding here, not in the page, because Safari's
    in-page decode of its own MediaRecorder mp4 is the step that never worked on an iPhone."""
    with tempfile.NamedTemporaryFile(suffix=".audio") as f:
        f.write(data)
        f.flush()
        p = subprocess.run(["ffmpeg", "-v", "error", "-i", f.name, "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                           capture_output=True, timeout=30)
    if p.returncode or not p.stdout:
        raise ValueError("ffmpeg: " + p.stderr.decode(errors="replace")[-200:])
    return np.frombuffer(p.stdout, dtype=np.int16).astype(np.float32) / 32768


def transcribe(a):
    with ASR_LOCK:
        return fix_places(ASR.recognize(a, sample_rate=16000).strip())


def keep_empty(data, ctype):
    EMPTY_DIR.mkdir(exist_ok=True)
    (EMPTY_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{ctype.replace('/', '_').split(';')[0]}").write_bytes(data)
    for old in sorted(EMPTY_DIR.iterdir())[:-20]:
        old.unlink()


def translate(text, src, me="", ctx=()):
    system, ask = build(text, src, me, ctx)
    cmd = ["claude", "-p", "--model", "opus", "--effort", "low", "--system-prompt", system, "--tools", "",
           "--output-format", "json", "--setting-sources", "", ask]
    p = subprocess.run(cmd, capture_output=True, text=True, env=ENV, timeout=60, cwd="/tmp")
    d = json.loads(p.stdout)
    if d.get("is_error"):
        raise RuntimeError(str(d.get("result"))[:200])
    return d["result"].strip().strip("<>").strip()


class H(BaseHTTPRequestHandler):
    def reply(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self.reply(200, {"ok": True}) if self.path == "/health" else self.reply(404, {"error": "not found"})

    def do_POST(self):
        path, _, query = self.path.partition("?")
        if path not in ("/stt", "/translate"):
            return self.reply(404, {"error": "not found"})
        if not SECRET or not hmac.compare_digest(self.headers.get("X-Origin-Secret", ""), SECRET):
            return self.reply(403, {"error": "forbidden"})
        if path == "/stt":
            return self.stt(query)
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 16384)))
            text, src = str(body.get("text", "")).strip(), body.get("from")
            me, ctx = body.get("me"), body.get("ctx")
        except Exception:
            return self.reply(400, {"error": "bad json"})
        if src not in SYS or not text or len(text) > MAX_CHARS:
            return self.reply(400, {"error": f"need text (1-{MAX_CHARS} chars) and from en|es"})
        if not SLOTS.acquire(timeout=20):
            return self.reply(503, {"error": "busy"})
        t = time.time()
        try:
            out = translate(text, src, me, ctx)
        except Exception as e:
            self.log_message("translate failed: %s", e)
            return self.reply(502, {"error": "translation failed"})
        finally:
            SLOTS.release()
        ms = int((time.time() - t) * 1000)
        self.log_message("%s %d chars ctx %d %d ms", src, len(text), len(ctx) if isinstance(ctx, list) else 0, ms)
        self.reply(200, {"text": out, "ms": ms})

    def stt(self, query):
        n = int(self.headers.get("Content-Length") or 0)
        if not n or n > MAX_AUDIO:
            return self.reply(413, {"error": "audio empty or longer than ~30 s"})
        data, ctype = self.rfile.read(n), self.headers.get("Content-Type", "?")
        t = time.time()
        try:
            a = decode(data)
            out = transcribe(a)
        except Exception as e:
            self.log_message("stt failed (%s, %d bytes): %s", ctype, n, e)
            return self.reply(400, {"error": "stt_failed"})
        ms = int((time.time() - t) * 1000)
        peak = float(np.abs(a).max()) if a.size else 0.0
        self.log_message("stt %s %s %d bytes %.1f s peak %.3f %d ms%s", query, ctype, n, a.size / 16000, peak, ms,
                         "" if out else " EMPTY")
        if not out:
            keep_empty(data, ctype)
        self.reply(200, {"text": out, "ms": ms, "seconds": round(a.size / 16000, 1), "peak": round(peak, 3)})


if __name__ == "__main__":
    if not SECRET:
        raise SystemExit("ORIGIN_SECRET is not set")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
