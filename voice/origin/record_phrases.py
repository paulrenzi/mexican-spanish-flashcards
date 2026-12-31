"""Records every phrase in phrases.js for sound.js, with the server's own voice. Run on claude-dev, in voice/origin, with its .venv python:
  node -e 'const fs=require("fs");global.window={};eval(fs.readFileSync("../../spell.js","utf8"));const P=new Function(fs.readFileSync("../../phrases.js","utf8")+";return PHRASES")();fs.writeFileSync("/tmp/lines.json",JSON.stringify([...new Set(P.map(p=>window.oraleSpell(p.es)))]))'
  python record_phrases.py /tmp/lines.json OUTDIR 0 2 &  python record_phrases.py /tmp/lines.json OUTDIR 1 2      (about 11 minutes)
  python record_phrases.py /tmp/lines.json OUTDIR pack ../../audio/phrases-N.bin     then set BOOK in sound.js to the new name
Each line is checked by speech recognition and said again, up to five times, until it is heard right; the best one is kept."""
import json,sys,re,unicodedata,difflib,pathlib,os,time
import numpy as np, onnxruntime as ort, onnx_asr
L = json.load(open(sys.argv[1])); out = pathlib.Path(sys.argv[2]); out.mkdir(exist_ok=True)
if sys.argv[3] == "pack":
    index, data = {}, b""
    for i, line in enumerate(L):
        b = (out / f"{i}.mp3").read_bytes(); index[line] = [len(data), len(b)]; data += b
    head = json.dumps(index, ensure_ascii=False, separators=(",", ":")).encode()
    pathlib.Path(sys.argv[4]).write_bytes(len(head).to_bytes(4, "little") + head + data)
    print(len(L), "lines", len(data) / 1e6, "MB"); sys.exit()
from speech import samples, mp3
k, n = int(sys.argv[3]), int(sys.argv[4])
so=ort.SessionOptions(); so.intra_op_num_threads=1; asr=onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3",quantization="int8",sess_options=so)
f=lambda s: re.sub(r"[^a-zñ]","","".join(c for c in unicodedata.normalize("NFD",s.lower().replace("ñ","~")) if not unicodedata.combining(c)).replace("~","ñ"))
t0=time.time()
for i in range(k,len(L),n):
    if (out/f"{i}.json").exists(): continue
    best=None
    for noise in (None,None,.4,.2,.8):
        a=samples(L[i],noise,None if noise is None else noise+.1)
        x=np.interp(np.arange(0,len(a),22050/16000),np.arange(len(a)),a).astype(np.float32); h=asr.recognize(x,sample_rate=16000)
        s=difflib.SequenceMatcher(None,f(L[i]),f(h)).ratio()
        if best is None or s>best[0]: best=(s,h,a)
        if s>.985: break
    (out/f"{i}.mp3").write_bytes(mp3(best[2])); (out/f"{i}.json").write_text(json.dumps([best[0],best[1],len(best[2])/22050],ensure_ascii=False))
print("done",k,round(time.time()-t0))
