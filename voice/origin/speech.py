"""Spanish text -> MP3, with Piper (github.com/OHF-voice/piper1-gpl) and two of its voices, one for each answer to "I'm a man / woman":
  f = es_MX "claude" (Apache-2.0)     m = es_ES "sharvard", speaker M (CC BY 3.0), told to pronounce like Latin America ("gracias" with an s)
Piper's only Mexican man, "ald", garbles half of what he says; docs/OFFLINE-20261231.md has the numbers. He needs Piper 1.5 or newer.
The page writes numbers, prices and times out as words first (spell.js). The voice files live outside the repo; README says where from."""
import json, os, pathlib, subprocess, threading

import numpy as np
import onnxruntime as ort
from piper import PiperVoice, SynthesisConfig
from piper.config import PiperConfig

DIR = pathlib.Path(os.environ.get("VOICE_DIR", pathlib.Path.home() / ".local/share/mx-voice"))
# The same pace and variation as offline/src/engine.js.
VOICES = {"f": {"file": "es_MX-claude-high.onnx", "speaker": None, "length": 1.1, "noise": 0.667, "noise_w": 0.8},
          "m": {"file": "es_ES-sharvard-medium.onnx", "speaker": 0, "length": 1.25, "noise": 0.5, "noise_w": 0.333}}
RATE = 22050
LOCK = threading.Lock()


def load(v):
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2  # the box is shared
    path = DIR / v["file"]
    conf = json.loads(path.with_name(path.name + ".json").read_text(encoding="utf-8"))
    conf["espeak"]["voice"] = "es-419"
    return PiperVoice(config=PiperConfig.from_dict(conf), session=ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"]))


for _v in VOICES.values():
    _v["voice"] = load(_v)


def samples(text, me="f", noise=None, noise_w=None):
    """float32 at 22,050 Hz: a breath of silence first, because a phone's speaker swallows the first instant, and between sentences."""
    v = VOICES["m" if me == "m" else "f"]
    how = SynthesisConfig(speaker_id=v["speaker"], length_scale=v["length"], noise_scale=noise or v["noise"], noise_w_scale=noise_w or v["noise_w"])
    out = [np.zeros(int(RATE * 0.12), np.float32)]
    with LOCK:
        for c in v["voice"].synthesize(text, how):
            out += [c.audio_float_array * 0.95, np.zeros(int(RATE * 0.18), np.float32)]
    return np.concatenate(out) if len(out) > 1 else np.zeros(0, np.float32)


def mp3(a):
    p = subprocess.run(["ffmpeg", "-v", "error", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-", "-c:a", "libmp3lame",
                        "-b:a", "40k", "-f", "mp3", "-"], input=(a * 32767).astype("<i2").tobytes(), capture_output=True, timeout=30)
    if p.returncode or not p.stdout:
        raise ValueError("ffmpeg: " + p.stderr.decode(errors="replace")[-200:])
    return p.stdout
