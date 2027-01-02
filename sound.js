// Spanish out loud. Órale plays its own recordings through one <audio> element, like a song, because the iPhone's built-in
// speech goes silent without an error once a page has used the microphone (WebKit bugs 321436 and 218815).
// Where the sound comes from, in order: the phrasebook's recordings (audio/, kept on the phone), our server (/tts), the
// offline pack's voice, and only when there is nothing else, the phone's own voice.
(() => {
  const API = "https://mx-voice.paulmichaelrenzi.workers.dev";
  const SLOW = 0.7;
  const $ = (id) => document.getElementById(id);
  // "I'm a man / woman", picked in Talk, is also whose voice speaks. Nobody picked: the woman's.
  const picked = () => { try { return localStorage.getItem("orale:me") || ""; } catch { return ""; } };
  const who = () => (picked() === "m" ? "m" : "f"), otherOf = (w) => (w === "m" ? "f" : "m");

  // "playback" is the loudspeaker, silent switch or not. Talk sets it to "auto" before it opens the microphone.
  function session(type) { try { if (navigator.audioSession) navigator.audioSession.type = type; } catch {} }
  let toastOff = 0;
  function toast(msg) {
    $("toast").textContent = msg;
    $("toast").classList.remove("hidden");
    clearTimeout(toastOff);
    toastOff = setTimeout(() => $("toast").classList.add("hidden"), 7000);
  }

  // ---------- The player ----------
  const wav = (n) => { // n samples of silence
    const b = new DataView(new ArrayBuffer(44 + n * 2)), s = (at, t) => [...t].forEach((c, i) => b.setUint8(at + i, c.charCodeAt(0)));
    s(0, "RIFF"); b.setUint32(4, 36 + n * 2, true); s(8, "WAVEfmt "); b.setUint32(16, 16, true); b.setUint16(20, 1, true); b.setUint16(22, 1, true);
    b.setUint32(24, 22050, true); b.setUint32(28, 44100, true); b.setUint16(32, 2, true); b.setUint16(34, 16, true); s(36, "data"); b.setUint32(40, n * 2, true);
    return b.buffer;
  };
  const SILENCE = URL.createObjectURL(new Blob([wav(2205)], { type: "audio/wav" }));
  const el = new Audio();
  el.preload = "auto";
  let turn = 0, button = null, other = null, watch = 0, open = false, told = false;

  // Every speaker button shows what it is doing: busy (getting the sound), then playing.
  function mark(btn, state) {
    if (button && button !== btn) mark(button, "");
    button = state ? btn : null;
    if (!btn) return;
    btn.classList.toggle("busy", state === "busy");
    btn.classList.toggle("playing", state === "playing");
    btn.setAttribute("aria-busy", state === "busy");
  }
  function stop() {
    turn++;
    clearTimeout(watch);
    el.onended = el.ontimeupdate = el.onerror = null;
    el.pause();
    other?.close().catch(() => {});
    other = null;
    if (window.speechSynthesis?.speaking || window.speechSynthesis?.pending) speechSynthesis.cancel();
    mark(button, "");
  }
  // A phone lets a page make sound only from a tap, but an element that played in a tap may play again later without one.
  // So each tap plays a moment of silence while the real sound is on its way.
  function hold() {
    el.src = SILENCE;
    el.play().then(() => (open = true), () => {});
  }
  document.addEventListener("click", (e) => { if (!open && !button && !e.target.closest?.(".mic")) hold(); }, true);

  // The first success, and every failure, goes in our server's log: there is no other way to know what a real phone did. No words are sent.
  function report(ok, why, src) {
    if ((ok && told) || !navigator.onLine) return;
    if (ok) told = true;
    const app = navigator.standalone ? "app" : "tab", os = (navigator.userAgent.match(/(?:OS|Version|Android|Chrome)[ /][\d_.]+/g) || []).join(" ");
    fetch(API + "/played", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ok, why, src, app, os }), keepalive: true }).catch(() => {});
  }

  async function say(text, { btn = null, slow = false } = {}) {
    if (btn && btn === button) return stop(); // tap again to stop
    stop();
    const my = turn, line = window.oraleSpell(text, picked()), tapped = navigator.userActivation?.isActive ?? !!window.event;
    $("toast").classList.add("hidden");
    if (!line) return;
    session("playback");
    mark(btn, "busy");
    let got = made.get(who() + line);
    if (!got?.url) {
      if (!canMake(line)) return phoneVoice(text, slow, btn, "No signal, and the offline voice isn't on this phone.");
      if (tapped) hold();
      try { got = await make(line); }
      catch (e) { return my === turn ? phoneVoice(text, slow, btn, e.message) : undefined; }
      if (my !== turn) return;
    }
    play(got, my, btn, slow, false);
  }
  function play(got, my, btn, slow, again) {
    const failed = (why) => {
      if (my !== turn) return;
      if (!again && why !== "NotAllowedError") return window.AudioContext ? otherWay(got, my, slow, why) : play(got, my, btn, slow, true);
      stop();
      report(false, why, got.src);
      toast(why === "NotAllowedError" ? "Tap the speaker to hear it." : `The sound didn't play (${why}). Close Órale completely and open it again.`);
    };
    clearTimeout(watch);
    el.onerror = () => failed("error " + (el.error?.code ?? "?"));
    el.onended = () => { if (my === turn) stop(); };
    el.ontimeupdate = () => {
      if (my !== turn || !el.currentTime) return;
      el.ontimeupdate = null;
      clearTimeout(watch);
      report(true, "", got.src);
    };
    el.src = got.url;
    el.playbackRate = el.defaultPlaybackRate = slow ? SLOW : 1;
    el.preservesPitch = el.webkitPreservesPitch = true;
    mark(btn, "playing");
    watch = setTimeout(() => failed("no sound started"), 2500);
    el.play().then(() => (open = true), (e) => { if (e.name !== "AbortError") failed(e.name); });
  }

  // If the <audio> element will not have it, the same sound goes through Web Audio, which shares nothing with it but the speaker.
  async function otherWay(got, my, slow, first) {
    clearTimeout(watch);
    el.onended = el.ontimeupdate = el.onerror = null;
    el.pause();
    let why = "no sound started";
    try {
      const ctx = (other = new AudioContext());
      ctx.resume();
      const node = ctx.createBufferSource();
      node.buffer = await ctx.decodeAudioData(await got.blob.arrayBuffer());
      if (my !== turn) return;
      node.playbackRate.value = slow ? 0.8 : 1; // this way the pitch drops too, so not as slow
      node.connect(ctx.destination);
      node.onended = () => { if (my === turn) stop(); };
      node.start();
      await new Promise((ok) => setTimeout(ok, 700));
      if (my !== turn || ctx.currentTime > 0) return report(true, first, got.src + ", second way");
    } catch (e) { why = e.name; }
    if (my !== turn) return;
    stop();
    report(false, first + ", then " + why, got.src);
    toast(`The sound didn't play (${first}, ${why}). Close Órale completely and open it again.`);
  }

  // The phone's own voice, for when there is no signal and no offline voice. It may stay silent, and then we say so.
  function phoneVoice(text, slow, btn, why) {
    const my = turn, voices = window.speechSynthesis?.getVoices().filter((v) => /^es/i.test(v.lang)) ?? [];
    const fail = () => { if (my === turn) { stop(); report(false, why, "phone"); toast(why); } };
    if (!window.speechSynthesis) return fail();
    const u = (say.last = new SpeechSynthesisUtterance(window.oraleSpell(text, picked())));
    u.voice = voices.find((v) => /mx/i.test(v.lang)) || voices.find((v) => /us|419/i.test(v.lang)) || voices[0] || null;
    u.lang = u.voice?.lang || "es-MX";
    u.rate = slow ? 0.55 : 0.85;
    u.onstart = () => { clearTimeout(watch); if (my === turn) mark(btn, "playing"); };
    u.onend = () => { if (my === turn) stop(); };
    u.onerror = fail;
    watch = setTimeout(fail, 2000);
    speechSynthesis.speak(u);
  }

  // ---------- Where the sound comes from ----------
  const made = new Map(); // voice + line -> {url, src}, or a promise of one
  function keep(key, blob, src) {
    const old = made.size > 60 && [...made].find(([, v]) => v.url && v.url !== el.src);
    if (old) { URL.revokeObjectURL(old[1].url); made.delete(old[0]); }
    const got = { url: URL.createObjectURL(blob), blob, src };
    made.set(key, got);
    return got;
  }
  const pack = () => window.oraleOffline;
  const lost = () => !navigator.onLine || !!window.oraleNoSignal?.();
  // The other voice's recordings are only for when there is no signal and this voice's are not on the phone.
  const recorded = (w, line) => books[w]?.get(line) || (lost() && books[otherOf(w)]?.get(line)) || null;
  const canMake = (line) => !!recorded(who(), line) || navigator.onLine || !!pack()?.canSay?.();
  function make(line) {
    const w = who(), key = w + line;
    if (made.has(key)) return Promise.resolve(made.get(key));
    const job = (async () => {
      const b = recorded(w, line);
      if (b) return keep((books[w]?.has(line) ? w : otherOf(w)) + line, b, "phrasebook");
      const local = !!pack()?.canSay?.();
      let why = "No signal, and the offline voice isn't on this phone.";
      if (!(local && lost())) {
        const c = new AbortController(), timer = setTimeout(() => c.abort(), local ? 5000 : 15000);
        try {
          const r = await fetch(API + "/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: line, me: w }), signal: c.signal });
          if (r.ok) return keep(key, await r.blob(), "server");
          why = "The voice server had a problem. Try again in a moment.";
        } catch {} finally { clearTimeout(timer); }
      }
      if (local) {
        try { return keep(pack().speaker() + line, new Blob([await pack().say(line)], { type: "audio/wav" }), "offline"); }
        catch (e) { console.warn("offline voice:", e.message); why = "The offline voice couldn't say that one."; }
      }
      throw new Error(why);
    })();
    made.set(key, job);
    const done = () => { if (made.get(key) === job) made.delete(key); }; // it failed, or the other voice stood in
    job.then(done, done);
    return job;
  }

  // ---------- The phrasebook's recordings: one file for each voice, fetched once when that voice is first used, a few seconds after opening, and kept ----------
  // Layout: 4 bytes = length of the index; the index, JSON {line: [start, length]}; then the MP3s end to end.
  const BOOKS = { f: "audio/phrases-3-f.bin", m: "audio/phrases-3-m.bin" }, books = {};
  const shelf = (mode, fn) => new Promise((ok, no) => {
    const r = indexedDB.open("orale-audio", 1);
    r.onupgradeneeded = () => r.result.createObjectStore("files");
    r.onerror = () => no(r.error);
    r.onsuccess = () => {
      const t = r.result.transaction("files", mode), q = fn(t.objectStore("files"));
      t.oncomplete = () => { r.result.close(); ok(q.result); };
      t.onabort = t.onerror = () => { r.result.close(); no(t.error); };
    };
  });
  async function openBook(w, fetchIt) {
    if (books[w]) return;
    let buf = await shelf("readonly", (s) => s.get(BOOKS[w])).catch(() => null);
    if (!buf) {
      const r = fetchIt && (await fetch(BOOKS[w]));
      if (!r?.ok) throw new Error(BOOKS[w] + " is not here");
      buf = await r.arrayBuffer();
      const old = await shelf("readonly", (s) => s.getAllKeys()).catch(() => []);
      await shelf("readwrite", (s) => { for (const k of old) if (!Object.values(BOOKS).includes(k)) s.delete(k); return s.put(buf, BOOKS[w]); }).catch(() => {});
    }
    const n = new DataView(buf).getUint32(0, true), index = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n)));
    books[w] = { size: Object.keys(index).length, has: (l) => l in index, get: (l) => l in index && new Blob([new Uint8Array(buf, 4 + n + index[l][0], index[l][1])], { type: "audio/mpeg" }) };
  }
  const tryBook = () => openBook(who(), true).catch((e) => { console.warn("phrase recordings:", e.message); return openBook(otherOf(who()), false).catch(() => {}); });
  setTimeout(tryBook, 800);
  addEventListener("online", tryBook);
  addEventListener("orale:me", () => { stop(); tryBook(); });

  window.oraleSay = say;
  window.oraleHush = stop;
  window.oraleSession = session;
  window.oraleBook = (w) => books[w]?.size || 0; // used by tests/
})();
