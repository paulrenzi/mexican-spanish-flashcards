// The offline pack: downloads it (in 8 MB parts, each checked, so a dropped connection picks up where it stopped),
// runs offline/engine.js in a worker, and captures plain sound for it. talk.js decides when to use it.
import { FILES } from "./offline/pack.js";
import * as disk from "./offline/store.js";

const ALL = FILES.flatMap((f) => f.sha.map((sha, i) => ({ f, i, sha, size: Math.min(f.part, f.size - i * f.part) })));
const store = { get: (k) => { try { return localStorage.getItem("orale:" + k); } catch { return null; } },
  set: (k, v) => { try { v == null ? localStorage.removeItem("orale:" + k) : localStorage.setItem("orale:" + k, v); } catch {} } };

const size = (parts) => parts.reduce((s, p) => s + p.size, 0);
// A file's voice is "m", "f" or "any" (both need it). Only the picked one is downloaded; one that is already here stays, as a stand-in.
const who = () => (store.get("me") === "m" ? "m" : "f"), otherOf = (w) => (w === "m" ? "f" : "m");
const needs = (w) => (p) => !p.f.voice || p.f.voice === "any" || p.f.voice === w;
// state is the translator's. The voice came later, so it has its own: a pack without it still works, silently.
const S = { state: "checking", voice: "none", stand: false, got: 0, total: size(ALL.filter(needs(who()))), voiceSize: 0, error: "", speech: true };
const listeners = new Set();
const tell = () => listeners.forEach((fn) => fn(S));

async function missing(w = who()) {
  const have = new Set(await disk.keys());
  return ALL.filter((p) => needs(w)(p) && !have.has(p.sha));
}
let speaker = ""; // whose voice can speak from this phone; it needs the engine that came with it
async function count() {
  const w = who(), all = size(ALL.filter(needs(w))), m = await missing(w), core = m.filter((p) => !p.f.voice), left = size(core), voice = size(m) - left;
  const stand = !(await missing(otherOf(w))).some((p) => p.f.voice);
  const whole = size(ALL.filter((p) => p.f.voice && needs(w)(p) && !(stand && p.f.voice === "any")));
  S.state = !left ? "ready" : all - left - voice ? "partial" : "none";
  // An app update can change the engine and leave the models alone: keep using the old one while the new one is fetched.
  if (left && core.every((p) => p.f.name === "engine.js") && (await oldEngine())) S.state = "ready";
  S.voice = voice ? "none" : "ready";
  S.stand = !!voice && stand;
  S.voiceSize = whole;
  speaker = left ? "" : !voice ? w : stand ? otherOf(w) : "";
  [S.got, S.total] = S.state === "ready" ? [whole - voice, whole] : [all - left - voice, all];
  return left;
}
async function check() {
  try {
    const left = await count();
    if (S.got && left && left < 25e6 && navigator.onLine) { tell(); return download(false); }
  } catch { S.state = "unsupported"; }
  tell();
}

const oldEngine = async () => store.get("engine") && disk.get(store.get("engine"));

const hex = (b) => [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
async function fetchPart(p, signal) {
  const from = p.i * p.f.part, whole = p.f.sha.length === 1;
  const r = await fetch(p.f.url, { signal, cache: "no-store", headers: whole ? {} : { Range: `bytes=${from}-${from + p.size - 1}` } });
  if (!r.ok) throw new Error("HTTP " + r.status);
  let b = await r.arrayBuffer();
  if (!whole && r.status === 200) b = b.slice(from, from + p.size); // a server that ignores Range
  if (hex(await crypto.subtle.digest("SHA-256", b)) !== p.sha) throw new Error("damaged download");
  await disk.put(p.sha, b);
}

let job = null, running = null;
function download(voice = true) { // voice = false: only what the translator itself is missing
  return (running ??= Object.assign(fetchAll(voice).finally(() => (running = null)), { voice }));
}
async function fetchAll(voice) {
  job = new AbortController();
  const quiet = S.state === "ready" && !voice;
  if (S.state !== "ready") S.state = "loading"; else if (voice) S.voice = "loading";
  S.error = "";
  tell();
  navigator.storage?.persist?.().catch(() => {});
  let lock = null;
  const awake = async () => { try { lock = await navigator.wakeLock?.request("screen"); } catch {} };
  const again = () => document.visibilityState === "visible" && awake();
  if (!quiet) { awake(); document.addEventListener("visibilitychange", again); }
  try {
    const todo = (await missing()).filter((p) => voice || !p.f.voice), { signal } = job, engineToo = todo.some((p) => p.f.name === "engine.js");
    const next = async () => {
      for (let p; (p = todo.shift());) {
        for (let tries = 0; ; tries++) {
          try { await fetchPart(p, signal); break; }
          catch (e) {
            if (signal.aborted || tries === 3 || e.name === "QuotaExceededError") throw e;
            await new Promise((ok) => setTimeout(ok, 1500 * (tries + 1)));
          }
        }
        if (!quiet) S.got += p.size;
        tell();
      }
    };
    await Promise.all([next(), next(), next()]);
    if (!(await count())) {
      if (engineToo && !waiting.size) stopEngine(); // the next line starts the new one
      const keep = new Set(ALL.map((p) => p.sha));
      for (const k of await disk.keys()) if (!keep.has(k)) await disk.del(k);
    }
  } catch (e) {
    S.error = job.signal.aborted ? "" : e.name === "QuotaExceededError" ? "This phone is out of space. Free up about half a gigabyte and try again."
      : "The download stopped. What you have is saved; tap to carry on.";
    job.abort();
    await count().catch(() => {});
  }
  document.removeEventListener("visibilitychange", again);
  lock?.release?.().catch(() => {});
  job = null;
  tell();
}
const pause = () => job?.abort();
// Man or woman changed: count again for that voice, and point a download that is running at it.
addEventListener("orale:me", async () => {
  const was = running;
  pause();
  await was;
  await check();
  if (was) download(was.voice);
});
async function remove() {
  pause();
  stopEngine();
  await disk.clear();
  retrySpeech();
  store.set("tight", null);
  tight = false;
  await check();
}

// ---------- Engine ----------
let worker = null, seq = 0;
const waiting = new Map(), loaded = new Map();
function stopEngine(why) {
  worker?.terminate();
  worker = null;
  loaded.clear();
  for (const { no } of waiting.values()) no(new Error(why || "stopped"));
  waiting.clear();
}
async function engine() {
  if (worker) return worker;
  const now = FILES.find((x) => x.name === "engine.js").sha[0];
  let code = await disk.get(now);
  if (code) store.set("engine", now); else code = await oldEngine();
  const url = URL.createObjectURL(new Blob([code], { type: "text/javascript" }));
  worker ??= new Worker(url, { type: "module" });
  worker.onmessage = ({ data }) => {
    const w = waiting.get(data.id);
    waiting.delete(data.id);
    if (w) "ok" in data ? w.ok(data.ok) : w.no(new Error(data.error));
  };
  worker.onerror = (e) => stopEngine(e.message || "engine failed");
  return worker;
}
async function ask(msg, transfer = []) {
  const w = await engine(), id = ++seq;
  return new Promise((ok, no) => { waiting.set(id, { ok, no }); w.postMessage({ ...msg, id }, transfer); });
}
// A phone short of memory closes the page without a word, most likely while a model loads or listens. The note left here
// says so on the next visit. After one crash only one model is held at a time (slower, about half the memory); after a
// second, speech, the biggest, is switched off. Leaving the page normally clears the note.
async function noted(fn) {
  store.set("loading", "1");
  try { return await fn(); } finally { store.set("loading", null); }
}
addEventListener("pagehide", () => store.set("loading", null));
document.addEventListener("visibilitychange", () => document.visibilityState === "hidden" && store.set("loading", null));
function retrySpeech() { store.set("nospeech", null); S.speech = true; tell(); }
function load(what) {
  if (!loaded.has(what)) loaded.set(what, (async () => {
    try { await noted(() => ask({ op: "load", what: [what] })); }
    catch (e) { loaded.delete(what); throw e; }
  })());
  return loaded.get(what);
}
let tight = !!store.get("tight"), turn = Promise.resolve();
if (store.get("loading")) { store.set(tight ? "nospeech" : "tight", "1"); tight = true; }
store.set("loading", null);
S.speech = !store.get("nospeech");
function use(what, msg, transfer) {
  const go = async () => {
    if (tight && loaded.size && !loaded.has(what)) stopEngine();
    await load(what);
    return msg && noted(() => ask(msg, transfer));
  };
  return tight ? (turn = turn.catch(() => {}).then(go)) : go();
}

// ---------- Plain sound, straight from the microphone (Safari cannot decode its own recordings in the page) ----------
const TAP = URL.createObjectURL(new Blob([`registerProcessor("tap", class extends AudioWorkletProcessor {
  process(i) { if (i[0][0]) this.port.postMessage(i[0][0].slice()); return true; } });`], { type: "text/javascript" }));
function to16k(x, rate) {
  if (rate === 16000) return x;
  const step = rate / 16000, n = Math.floor(x.length / step), out = new Float32Array(n), half = Math.ceil(step * 8);
  for (let i = 0; i < n; i++) { // windowed sinc: keeps everything under 8 kHz, folds nothing back
    const at = i * step, a = Math.max(0, Math.ceil(at - half)), b = Math.min(x.length - 1, Math.floor(at + half));
    let s = 0, w = 0;
    for (let j = a; j <= b; j++) {
      const d = (j - at) / step, k = (d ? Math.sin(Math.PI * d) / (Math.PI * d) : 1) * (0.5 + 0.5 * Math.cos((Math.PI * (j - at)) / (half + 1)));
      s += x[j] * k;
      w += k;
    }
    out[i] = s / w;
  }
  return out;
}
// Call capture() inside the tap, before anything is awaited: an iPhone only starts sound from a tap.
function capture() {
  const ctx = new (window.AudioContext || window.webkitAudioContext)(), chunks = [];
  ctx.resume();
  const mod = ctx.audioWorklet.addModule(TAP);
  return {
    async from(stream) {
      await mod;
      const node = new AudioWorkletNode(ctx, "tap", { numberOfOutputs: 0 });
      node.port.onmessage = (e) => chunks.push(e.data);
      ctx.createMediaStreamSource(stream).connect(node);
    },
    end() {
      const rate = ctx.sampleRate, all = new Float32Array(chunks.reduce((s, c) => s + c.length, 0));
      let at = 0;
      for (const c of chunks) { all.set(c, at); at += c.length; }
      ctx.close().catch(() => {});
      return to16k(all, rate);
    },
  };
}

window.oraleOffline = {
  get status() { return S; },
  ready: () => S.state === "ready",
  canHear: () => S.state === "ready" && S.speech,
  canSay: () => S.state === "ready" && !!speaker,
  speaker: () => speaker,
  onchange(fn) { listeners.add(fn); fn(S); },
  download, pause, remove, capture, retrySpeech,
  warm: async (froms) => { for (const w of [...(S.speech ? ["stt"] : []), ...froms, ...(speaker ? ["voice-" + speaker] : [])].slice(0, tight ? 1 : 9)) await use(w).catch(() => {}); },
  stt: (audio, lang) => use("stt", { op: "stt", audio, lang }, [audio.buffer]),
  mt: (text, from, me) => use(from, { op: "mt", text, from, me }),
  say: (text) => use("voice-" + speaker, { op: "say", text, who: speaker }),
};
dispatchEvent(new Event("orale:pack"));
check();
