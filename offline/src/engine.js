// The offline half of Talk, in a Web Worker: NVIDIA Canary 180M Flash (speech to text, Spanish and English), opus-mt
// (translation) and a Piper voice (Spanish out loud). Everything comes from the pack that offline.js stored; nothing here touches the network.
// Built into ../engine.js by build.mjs, because the page itself has no build step.
import * as ort from "onnxruntime-web/wasm";
import { env, pipeline } from "@huggingface/transformers";
import { FILES, STUBS } from "./pack.js";
import createPiper from "./piper.gen.cjs"; // written by build.mjs, like the next one
import PIPER from "./piper.gen.json";
import { get } from "../store.js";
import { afterEnglish, afterSpanish, beforeEnglish, beforeSpanish, sentences } from "./mexican.js";

// An iPhone closes a page that holds too much memory, and the garbage collector is in no hurry with half a gigabyte of model
// files. So files are read a part at a time, and every buffer is let go by hand (transfer(0)) the moment it has been copied.
const drop = (b) => b.transfer?.(0);
async function part(f, i) {
  const b = await get(f.sha[i]);
  if (!b) throw new Error("offline pack is missing " + f.name);
  return b;
}
async function bytes(name) {
  const f = FILES.find((x) => x.name === name), out = new Uint8Array(f.size);
  for (let i = 0; i < f.sha.length; i++) {
    const b = await part(f, i);
    out.set(new Uint8Array(b), i * f.part);
    drop(b);
  }
  return out;
}
// The big models start from a stub (see stub.mjs), with their own file alongside for the weights.
let stubs = null;
async function stubOf(name) {
  stubs ??= await bytes("stubs.bin");
  const [at, len] = STUBS[name];
  return stubs.slice(at, at + len);
}
const create = ort.InferenceSession.create.bind(ort.InferenceSession);
ort.InferenceSession.create = async (model, opt) => { // transformers.js comes through here too, with a stub it got from customCache
  const name = Object.keys(STUBS).find((n) => STUBS[n][1] === model.byteLength), data = name && (await bytes(name));
  const s = await create(model, { ...opt, ...SESSION, ...(data && { externalData: [{ path: "w", data }] }) });
  if (data) drop(data.buffer);
  return s;
};
const SESSION = { executionProviders: ["wasm"], enableCpuMemArena: false, extra: { session: { disable_prepacking: "1" } } };

let started = null;
const start = () => (started ??= (async () => {
  const wasm = await bytes("ort.wasm");
  for (const w of [ort.env.wasm, env.backends.onnx.wasm]) { w.wasmBinary = wasm.buffer; w.wasmPaths = undefined; w.numThreads = 1; w.proxy = false; }
  env.allowLocalModels = false;
  env.useBrowserCache = false;
  env.useWasmCache = false;
  env.useCustomCache = true;
  env.customCache = {
    async match(key) {
      const f = FILES.find((x) => String(key).endsWith("/" + x.name));
      if (!f) return;
      const b = await (STUBS[f.name] ? stubOf : bytes)(f.name);
      return new Response(b, { headers: { "Content-Length": b.length } });
    },
    async put() {},
  };
  env.fetch = async () => new Response("", { status: 404 }); // an optional file that is not in the pack simply does not exist
})());

// ---------- Speech to text ----------
let stt = null;
const loadStt = () => (stt ??= (async () => {
  await start();
  const make = async (name) => ort.InferenceSession.create(await (STUBS[name] ? stubOf : bytes)(name));
  const mel = await make("mel.onnx"), enc = await make("canary/encoder.onnx"), dec = await make("canary/decoder.onnx");
  const vocab = new TextDecoder().decode(await bytes("canary/vocab.txt")).split("\n").filter(Boolean).map((l) => l.slice(0, l.lastIndexOf(" ")).replaceAll("▁", " "));
  return { mel, enc, dec, vocab, id: new Map(vocab.map((t, i) => [t, i])) };
})());

const i64 = (a, dims) => new ort.Tensor("int64", BigInt64Array.from(a, BigInt), dims);

async function transcribe(audio, lang) {
  const m = await loadStt();
  const feats = await m.mel.run({ waveforms: new ort.Tensor("float32", audio, [1, audio.length]), waveforms_lens: i64([audio.length], [1]) });
  const enc = await m.enc.run({ audio_signal: feats.features, length: feats.features_lens });
  const tok = [" ", "<|startofcontext|>", "<|startoftranscript|>", "<|emo:undefined|>", `<|${lang}|>`, `<|${lang}|>`, "<|pnc|>", "<|noitn|>", "<|notimestamp|>", "<|nodiarize|>"].map((t) => m.id.get(t));
  const eos = m.id.get("<|endoftext|>"), limit = Math.ceil(audio.length / 16000 * 12) + 12, out = [];
  let mems = new ort.Tensor("float32", new Float32Array(0), [8, 1, 0, 1024]), ids = tok;
  while (out.length < limit) {
    const r = await m.dec.run({ input_ids: i64(ids, [1, ids.length]), encoder_embeddings: enc.encoder_embeddings, encoder_mask: enc.encoder_mask, decoder_mems: mems });
    const n = r.logits.dims[2], last = r.logits.data.subarray(r.logits.data.length - n);
    let best = 0;
    for (let i = 1; i < n; i++) if (last[i] > last[best]) best = i;
    if (best === eos) break;
    out.push(best);
    ids = [best];
    mems = r.decoder_hidden_states;
  }
  return out.map((i) => m.vocab[i]).filter((t) => !t.startsWith("<|")).join("").replace(/\s+/g, " ").trim();
}

// ---------- Translation ----------
const MT = { en: "opus-mt-en-es", es: "opus-mt-es-en" }, mt = {};
const loadMt = (from) => (mt[from] ??= start().then(() => pipeline("translation", "Xenova/" + MT[from], { dtype: "q8", device: "wasm" })));

async function translate(text, from, me) {
  const t = await loadMt(from), out = [];
  for (const s of sentences(text)) { // one at a time: given two, the model sometimes drops one without a word
    const line = from === "en" ? beforeEnglish(s) : beforeSpanish(s);
    const got = (await t(line, { max_new_tokens: 160 }))[0].translation_text.trim();
    out.push(from === "en" ? afterSpanish(got, me) : afterEnglish(got));
  }
  return out.join(" ");
}

// ---------- Spanish out loud: spelling -> sounds (espeak-ng, by way of piper-wasm) -> voice. Same voice and settings as the server's ----------
const RATE = 22050;
// scales: variation, pace, variation of the rhythm. The same numbers as VOICES in voice/origin/speech.py. One voice is held at a time.
const VOICES = { f: { file: "voice", scales: [0.667, 1.1, 0.8] }, m: { file: "voice-m", scales: [0.5, 1.25, 0.333], speaker: 0 } };
let voice = null, held = "";
function loadVoice(who) {
  if (held === who && voice) return voice;
  const before = voice, { file } = VOICES[who];
  held = who;
  return (voice = (async () => {
    (await before?.catch(() => {}))?.run.release();
    await start();
    const sounds = await bytes("sounds.bin"), data = await bytes(file + ".onnx");
    const run = await create(await bytes(file + "-stub.bin"), { ...SESSION, externalData: [{ path: "w", data }] });
    drop(data.buffer);
    return { ...VOICES[who], joins: PIPER.joins[who], run, wasm: await WebAssembly.compile(sounds.slice(0, PIPER.wasm)), spanish: sounds.slice(PIPER.wasm) };
  })());
}
async function soundIds(v, text) { // piper-wasm forgets where its data is after one line, so each line gets a fresh one (3 ms)
  let out = "";
  const m = await new Promise((ok, no) => createPiper({ instantiateWasm: (imports, done) => { WebAssembly.instantiate(v.wasm, imports).then(done).catch(no); return {}; }, getPreloadedPackage: () => v.spanish.slice().buffer, locateFile: (f) => f, print: (l) => (out += l), printErr: () => {} }).then(ok, no));
  m.FS.writeFile("/voice.json", JSON.stringify(PIPER.config));
  m.callMain(["-l", PIPER.config.espeak.voice, "-c", "/voice.json", "--input", JSON.stringify([{ text }]), "--espeak_data", "/espeak-ng-data"]);
  return join(JSON.parse(out).phoneme_ids, v.joins);
}
// His voice has one sound for each diphthong ("hay", "seis"), where piper-wasm writes two. Ids come with a 0 after each.
function join(ids, joins) {
  const out = [];
  for (let i = 0; i < ids.length; i++) {
    const j = joins.find(([a, b]) => ids[i] === a && ids[i + 1] === 0 && ids[i + 2] === b);
    out.push(j ? j[2] : ids[i]);
    if (j) i += 2;
  }
  return out;
}
async function say(text, who) {
  const v = await loadVoice(who), parts = [new Float32Array(RATE * 0.12)];
  // Playwright's WebKit on Windows stops piper-wasm now and then ("Out of bounds memory access"); WebKit on ARM never did in 2,400 lines. Saying it again works.
  const sounds = async (s) => { for (let tries = 1; ; tries++) try { return await soundIds(v, s); } catch (e) { console.warn("piper-wasm:", e.message); if (tries === 4) throw e; } };
  for (const s of text.split(/(?<=[.?!])\s+/).filter((x) => /[\p{L}\d]/u.test(x))) {
    const ids = await sounds(s);
    const { output } = await v.run.run({ input: i64(ids, [1, ids.length]), input_lengths: i64([ids.length], [1]), scales: new ort.Tensor("float32", v.scales, [3]),
      ...(v.speaker != null && { sid: i64([v.speaker], [1]) }) });
    const top = output.data.reduce((a, x) => Math.max(a, Math.abs(x)), 1e-6);
    parts.push(output.data.map((x) => (x / top) * 0.95), new Float32Array(RATE * 0.18));
  }
  const n = parts.reduce((a, p) => a + p.length, 0), b = new DataView(new ArrayBuffer(44 + n * 2)), word = (at, t) => [...t].forEach((c, i) => b.setUint8(at + i, c.charCodeAt(0)));
  word(0, "RIFF"); b.setUint32(4, 36 + n * 2, true); word(8, "WAVEfmt "); b.setUint32(16, 16, true); b.setUint16(20, 1, true); b.setUint16(22, 1, true);
  b.setUint32(24, RATE, true); b.setUint32(28, RATE * 2, true); b.setUint16(32, 2, true); b.setUint16(34, 16, true); word(36, "data"); b.setUint32(40, n * 2, true);
  let at = 44;
  for (const p of parts) for (const x of p) { b.setInt16(at, x * 32767, true); at += 2; }
  return b.buffer;
}

const LOAD = { stt: loadStt, "voice-f": () => loadVoice("f"), "voice-m": () => loadVoice("m") };
const OPS = {
  load: async ({ what }) => { for (const w of what) await (LOAD[w] ? LOAD[w]() : loadMt(w)); },
  stt: ({ audio, lang }) => transcribe(audio, lang),
  mt: ({ text, from, me }) => translate(text, from, me),
  say: ({ text, who }) => say(text, who),
};
let queue = Promise.resolve();
self.onmessage = ({ data }) => {
  queue = queue.then(async () => {
    const t = performance.now();
    try { self.postMessage({ id: data.id, ok: await OPS[data.op](data), ms: Math.round(performance.now() - t) }); }
    catch (e) { self.postMessage({ id: data.id, error: String(e?.message || e) }); }
  });
};
