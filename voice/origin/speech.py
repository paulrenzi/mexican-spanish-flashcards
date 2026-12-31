"""Spanish text -> MP3, with Piper (github.com/OHF-voice/piper1-gpl) and its es_MX "claude" voice (Apache-2.0).
The page writes numbers, prices and times out as words first (spell.js). The voice file lives outside the repo; README says where from."""
import json, os, pathlib, subprocess, threading

import numpy as np
import onnxruntime as ort
from piper import PiperVoice, SynthesisConfig
from piper.config import PiperConfig

MODEL = pathlib.Path(os.environ.get("VOICE_MODEL", pathlib.Path.home() / ".local/share/mx-voice/es_MX-claude-high.onnx"))
RATE = 22050
_opts = ort.SessionOptions()
_opts.intra_op_num_threads = 2  # the box is shared
VOICE = PiperVoice(config=PiperConfig.from_dict(json.loads(MODEL.with_name(MODEL.name + ".json").read_text())),
                   session=ort.InferenceSession(str(MODEL), sess_options=_opts, providers=["CPUExecutionProvider"]))
LOCK = threading.Lock()


def samples(text, noise=None, noise_w=None):
    """float32 at 22,050 Hz: a breath of silence first, because a phone's speaker swallows the first instant, and between sentences."""
    out = [np.zeros(int(RATE * 0.12), np.float32)]
    with LOCK:
        for c in VOICE.synthesize(text, SynthesisConfig(length_scale=1.1, noise_scale=noise, noise_w_scale=noise_w)):
            out += [c.audio_float_array * 0.95, np.zeros(int(RATE * 0.18), np.float32)]
    return np.concatenate(out) if len(out) > 1 else np.zeros(0, np.float32)


def mp3(a):
    p = subprocess.run(["ffmpeg", "-v", "error", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-", "-c:a", "libmp3lame",
                        "-b:a", "40k", "-f", "mp3", "-"], input=(a * 32767).astype("<i2").tobytes(), capture_output=True, timeout=30)
    if p.returncode or not p.stdout:
        raise ValueError("ffmpeg: " + p.stderr.decode(errors="replace")[-200:])
    return p.stdout
