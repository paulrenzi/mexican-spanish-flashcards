"""Records every phrase in phrases.js for sound.js, in the server's own voices (V = f or m). Run in voice/origin, anywhere that has its
requirements, ffmpeg, and the voice files (VOICE_DIR); a desktop is faster than claude-dev, which is shared:
  node record_lines.cjs lines.json                                  the lines each voice has to say
  python record_phrases.py lines.json V OUTDIR 0 4   (and 1 4, 2 4, 3 4 at the same time)
  python record_phrases.py lines.json V OUTDIR pack ../../audio/phrases-N-V.bin     then put the new names in BOOKS in sound.js
  python record_phrases.py lines.json V OUTDIR unpack ../../audio/phrases-N-V.bin   starts from an older file, so only new lines are recorded
Each line is checked by speech recognition and said again, up to five times, until it is heard right; the best one is kept."""
import json,sys,re,unicodedata,difflib,pathlib,time
V = sys.argv[2]; L = json.load(open(sys.argv[1], encoding="utf-8"))[V]; out = pathlib.Path(sys.argv[3]); out.mkdir(exist_ok=True)
if sys.argv[4] == "pack":
    index, data = {}, b""
    for i, line in enumerate(L):
        b = (out / f"{i}.mp3").read_bytes(); index[line] = [len(data), len(b)]; data += b
    head = json.dumps(index, ensure_ascii=False, separators=(",", ":")).encode()
    pathlib.Path(sys.argv[5]).write_bytes(len(head).to_bytes(4, "little") + head + data)
    print(len(L), "lines", len(data) / 1e6, "MB"); sys.exit()
if sys.argv[4] == "unpack":
    b = pathlib.Path(sys.argv[5]).read_bytes(); n = int.from_bytes(b[:4], "little"); index = json.loads(b[4:4 + n]); have = [i for i, line in enumerate(L) if line in index]
    for i in have:
        at, size = index[L[i]]; (out / f"{i}.mp3").write_bytes(b[4 + n + at:4 + n + at + size]); (out / f"{i}.json").write_text("null")
    print(len(have), "kept,", len(L) - len(have), "to record"); sys.exit()
import numpy as np, onnxruntime as ort, onnx_asr
from speech import samples, mp3
k, n = int(sys.argv[4]), int(sys.argv[5])
so=ort.SessionOptions(); so.intra_op_num_threads=1; asr=onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3",quantization="int8",sess_options=so)
f=lambda s: re.sub(r"[^a-zñ]","","".join(c for c in unicodedata.normalize("NFD",s.lower().replace("ñ","~")) if not unicodedata.combining(c)).replace("~","ñ"))
t0=time.time()
for i in range(k,len(L),n):
    if (out/f"{i}.json").exists(): continue
    best=None
    for noise in (None,None,.4,.2,.8):
        a=samples(L[i],V,noise,None if noise is None else noise+.1)
        x=np.interp(np.arange(0,len(a),22050/16000),np.arange(len(a)),a).astype(np.float32); h=asr.recognize(x,sample_rate=16000)
        s=difflib.SequenceMatcher(None,f(L[i]),f(h)).ratio()
        if best is None or s>best[0]: best=(s,h,a)
        if s>.985: break
    (out/f"{i}.mp3").write_bytes(mp3(best[2])); (out/f"{i}.json").write_text(json.dumps([best[0],best[1],len(best[2])/22050],ensure_ascii=False),encoding="utf-8")
print("done",k,round(time.time()-t0))
