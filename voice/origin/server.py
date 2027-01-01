"""Speech-to-text and translation origin for voice dictation.

POST /stt?lang=es|en  body = the browser's own recording (mp4/webm/wav; ffmpeg decodes it)  ->  {"text": "...", "ms": 123}
POST /translate  {"text": "...", "from": "en"|"es", "me": "m"|"f"|"", "ctx": [{"from","text","out"}]}  ->  {"text": "...", "ms": 1234}
                 me = the app owner's gender, ctx = the last few turns (prompt.py builds the request)
POST /tts  {"text": Spanish, "me": "m"|"f"|""}  ->  audio/mpeg in that voice (speech.py: Piper on this CPU, free, no quota)
POST /played  {"ok", "why", "src", ...}  ->  {} ; only logged: did the speaker button really make a sound on that phone?
Header X-Origin-Secret must match ORIGIN_SECRET. Only the Cloudflare Worker knows it.

Speech-to-text is NVIDIA Parakeet TDT 0.6B v3 (CC-BY-4.0, int8 ONNX via onnx-asr) on this box's CPU:
free, no quota, ~0.08 s per second of audio. It beat Google and Whisper turbo on the 60-clip Mexican
Spanish set (content WER 8.2% vs 8.8%, tools/voice-eval). It detects the language itself; `lang` is logged only.

Every translation is one `claude -p` answer from Sonnet 5.6 at effort low on the Max plan login (claude_line.py),
never the paid API.
The en->es prompt is the one measured in tools/voice-eval/mt_workers_llm_v2.py (step0, §3b).
"""
import hmac, json, os, pathlib, subprocess, tempfile, threading, time

import numpy as np
import onnx_asr
import onnxruntime as ort
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from claude_line import Spares
from prompt import SYS, build, fix_places
from speech import mp3, samples

HERE = pathlib.Path(__file__).resolve().parent
SECRET = os.environ.get("ORIGIN_SECRET", "")
PORT = int(os.environ.get("PORT", "8791"))
MAX_CHARS = 400
MAX_SPOKEN = 900  # a translation with its numbers written out
SLOTS = threading.BoundedSemaphore(int(os.environ.get("SLOTS", "2")))
SPARES = Spares()
MAX_AUDIO = 1_000_000  # ~30 s of 16 kHz mono 16-bit WAV; a phone's AAC is far smaller
EMPTY_DIR = pathlib.Path("/tmp/mx-voice-empty")  # clips that came back blank, kept for diagnosis (last 20)
ASR_OPTS = ort.SessionOptions()
ASR_OPTS.intra_op_num_threads = 2  # a 2.5 s clip: 334 ms on 2 threads, 330 on 3, 446 on 4 (the box is shared, and 4 wait on the slowest)
ASR = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3", quantization="int8", sess_options=ASR_OPTS)
ASR_LOCK = threading.Lock()  # one transcription at a time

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
    out, warm = SPARES.answer(*build(text, src, me, ctx))
    return out.strip().strip("<>").strip(), warm


class H(BaseHTTPRequestHandler):
    def reply(self, code, obj):
        self.send(code, "application/json; charset=utf-8", json.dumps(obj, ensure_ascii=False).encode())

    def send(self, code, ctype, b):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self.reply(200, {"ok": True}) if self.path == "/health" else self.reply(404, {"error": "not found"})

    def do_POST(self):
        path, _, query = self.path.partition("?")
        if path not in ("/stt", "/translate", "/tts", "/played"):
            return self.reply(404, {"error": "not found"})
        if not SECRET or not hmac.compare_digest(self.headers.get("X-Origin-Secret", ""), SECRET):
            return self.reply(403, {"error": "forbidden"})
        if path == "/stt":
            return self.stt(query)
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 16384)))
            if path == "/played":
                self.log_message("played %s", json.dumps({k: str(v)[:80] for k, v in list(body.items())[:8]}))
                return self.reply(200, {})
            text, src = str(body.get("text", "")).strip(), body.get("from")
            me, ctx = body.get("me"), body.get("ctx")
        except Exception:
            return self.reply(400, {"error": "bad json"})
        if path == "/tts":
            return self.tts(text, me)
        if src not in SYS or not text or len(text) > MAX_CHARS:
            return self.reply(400, {"error": f"need text (1-{MAX_CHARS} chars) and from en|es"})
        if not SLOTS.acquire(timeout=20):
            return self.reply(503, {"error": "busy"})
        t = time.time()
        try:
            out, warm = translate(text, src, me, ctx)
        except Exception as e:
            self.log_message("translate failed: %s", e)
            return self.reply(502, {"error": "translation failed"})
        finally:
            SLOTS.release()
        ms = int((time.time() - t) * 1000)
        self.log_message("%s %d chars ctx %d %d ms%s", src, len(text), len(ctx) if isinstance(ctx, list) else 0, ms, "" if warm else " cold")
        self.reply(200, {"text": out, "ms": ms})

    def tts(self, text, me):
        if not text or len(text) > MAX_SPOKEN:
            return self.reply(400, {"error": f"need text (1-{MAX_SPOKEN} chars)"})
        t = time.time()
        try:
            a = samples(text, me)
            b = mp3(a)
        except Exception as e:
            self.log_message("tts failed: %s", e)
            return self.reply(502, {"error": "tts_failed"})
        self.log_message("tts %s %d chars %.1f s %d ms", "m" if me == "m" else "f", len(text), a.size / 22050, (time.time() - t) * 1000)
        self.send(200, "audio/mpeg", b)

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
    for src in SYS:
        SPARES.put(build("x", src)[0])
    threading.Thread(target=SPARES.keep_fresh, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
