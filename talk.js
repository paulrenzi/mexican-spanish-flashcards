// Talk: say it in English or Spanish, see it in the other. Mic -> Parakeet on our server (/stt) -> exact phrasebook match or Claude (/translate).
// With no signal, or one too weak to answer in time, the offline pack (offline.js) does both jobs on the phone.
(() => {
  const API = "https://mx-voice.paulmichaelrenzi.workers.dev";
  const MAX_SECONDS = 15;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  // ---------- Phrasebook match ----------
  // Exact or nothing. "Close enough" once answered "sin leche" with "with milk" and "Está lejos." with "Is it far?",
  // so accents, question marks and "No, ..." all count, and anything not word for word goes to Claude.
  const norm = (s) => {
    const q = /[¿?]/.test(s) ? "?" : "";
    return q + s.normalize("NFC").toLowerCase().replace(/\bno\s*,/g, "no|")
      .replace(/[¿?¡!.,;:"“”…]/g, " ").replace(/’/g, "'").replace(/\s+/g, " ").trim();
  };
  const bare = (n) => n.replace(/^(el|la|los|las|the|a|an) /, ""); // "la cubeta" = "cubeta", for single words only
  const plain = (s) => s.replace(/\s*\([^)]*\)/g, "").trim();
  const GENDERED = /\b(soy|estoy|me quedé)\s+\S*[oa]s?\b/i; // "Soy alérgico": depends on who is speaking, so Claude does it
  const INDEX = { es: new Map(), en: new Map() };
  const add = (lang, key, p, other) => {
    if (!key) return;
    const e = INDEX[lang].get(key);
    if (!e) INDEX[lang].set(key, { p, other });
    else if (p.kind === "word" && e.other && bare(norm(e.other)) !== bare(norm(other))) e.other = null; // one word, two meanings
  };
  PHRASES.forEach((p) => {
    if (/…|\.\.\./.test(p.es + p.en)) return; // fill in the blank
    const es = plain(p.es), en = plain(p.en);
    if (p.kind !== "word") {
      if (/ \/ /.test(es + en)) return; // "para aquí / para llevar" is two phrases in one
      if (!p.loose) add("es", norm(es), p, en);
      if (p.tu) add("es", norm(plain(p.tu)), p, en);
      if (!GENDERED.test(es)) add("en", norm(en), p, es);
      return;
    }
    const a = es.split(" / "), b = en.split(" / ");
    a.forEach((x, i) => add("es", bare(norm(x)), p, a.length === b.length ? b[i] : en));
    b.forEach((x, i) => add("en", bare(norm(x)), p, a.length === b.length ? a[i] : es));
  });
  function matchPhrase(text, lang) {
    const n = norm(text), hit = INDEX[lang].get(n);
    if (hit?.other) return hit;
    const w = INDEX[lang].get(bare(n));
    return w?.other && w.p.kind === "word" ? w : null;
  }
  window.matchPhrase = matchPhrase; // used by tests/

  // ---------- What Claude is told besides the line itself: who I am, and the last few turns ----------
  const MAX_CTX = 4, CTX_MINUTES = 15;
  let history = [];
  const context = () => history.filter((t) => Date.now() - t.at < CTX_MINUTES * 60000).slice(-MAX_CTX).map(({ from, text, out }) => ({ from, text, out }));
  let me = "";
  try { me = localStorage.getItem("orale:me") || ""; } catch {}
  const paintMe = () => document.querySelectorAll("[data-me]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.me === me));
  document.querySelectorAll("[data-me]").forEach((b) => b.addEventListener("click", () => {
    me = b.dataset.me;
    try { localStorage.setItem("orale:me", me); } catch {}
    paintMe();
    dispatchEvent(new Event("orale:me")); // the voice changes too: sound.js, offline.js
  }));
  paintMe();

  // ---------- Signal: a phone in a dead spot often still claims to be online, so believe the last request that failed ----------
  const LOST_FOR = 60000;
  const pack = () => window.oraleOffline;
  const canTranslate = () => !!pack()?.ready();
  const canHear = () => !!pack()?.canHear();
  let lostAt = 0;
  const noSignal = () => !navigator.onLine || Date.now() - lostAt < LOST_FOR;
  window.oraleNoSignal = noSignal; // sound.js asks too
  async function server(path, opts, ms) {
    const c = new AbortController(), timer = setTimeout(() => c.abort(), ms);
    try {
      const r = await fetch(API + path, { ...opts, signal: c.signal }), d = await r.json();
      lostAt = 0;
      return { ok: r.ok, d };
    } catch { lostAt = Date.now(); return null; }
    finally { clearTimeout(timer); paintPack(); }
  }
  addEventListener("online", () => { lostAt = 0; paintPack(); });
  addEventListener("offline", () => paintPack());

  // ---------- The offline pack: one line under the header, and the sheet it opens ----------
  const mb = (n) => Math.round(n / 1e6);
  const talking = () => document.body.dataset.mode === "talk";
  // An iPhone keeps Safari's storage and the home screen app's apart, so a pack downloaded in Safari would not be in the app.
  const inSafariTab = /iPhone|iPad/.test(navigator.userAgent) && navigator.standalone === false;
  function paintPack() {
    const s = pack()?.status;
    if (!s) return;
    const got = `${mb(s.got)} of ${mb(s.total)} MB`, lost = noSignal(), chat = !!$("turns").children.length;
    const quiet = s.state === "ready" && s.voice !== "ready"; // translates, but cannot say it
    const busy = s.state === "loading" || (quiet && s.voice === "loading"), some = s.state === "partial" || (quiet && s.got > 0 && !busy);
    const line = quiet && busy ? ["Getting the voice, keep this open", got]
      : quiet && !lost ? (some ? [s.error ? "Voice download stopped" : "Voice download paused", got] : chat ? null : [s.stand ? `Without signal it's still a ${me === "m" ? "woman" : "man"}'s voice` : "Hear it without signal too", s.stand ? "Fix" : "Get the voice"])
      : s.state === "loading" ? ["Downloading, keep this open", got]
      : s.state === "partial" ? [s.error ? "Download stopped" : "Download paused", got]
      : s.state === "ready" ? (lost ? ["No signal. Translating on this phone", ""] : chat ? null : ["Ready to work without signal", ""])
      : s.state === "none" ? (lost ? ["No signal. Phrases still work", "Why?"] : chat ? null : ["Make Talk work without signal", "Get it"]) : null;
    $("packBar").classList.toggle("hidden", !line);
    $("packBar").style.setProperty("--done", busy || some ? s.got / s.total : 0);
    if (line) { $("packBarTxt").textContent = line[0]; $("packBarMore").textContent = line[1]; }
    $("packText").textContent = {
      checking: "One moment…",
      none: `Download the translator to this phone and Talk works with no signal: it hears both languages and translates them right here. It's ${mb(s.total)} MB, so use Wi-Fi.`,
      loading: "Keep Órale open until it finishes. If it gets cut off, it picks up where it stopped.",
      partial: s.error || "What you have is saved. It picks up where it stopped.",
      ready: quiet ? s.error || (s.stand ? `With no signal, Talk still speaks in a ${me === "m" ? "woman" : "man"}'s voice, the one this phone has.` : "The translator is on this phone, but without its voice. Add it and Talk also says the Spanish out loud with no signal.") + ` ${me === "m" ? "The man's" : "The woman's"} voice is ${mb(s.voiceSize)} MB, so use Wi-Fi.`
        : "It's on this phone. When there's no signal, or not enough, Talk switches to it by itself.",
      unsupported: "This browser won't let Órale store the translator. A private window can cause that.",
    }[s.state];
    $("packNote").textContent = s.state === "none" && inSafariTab
      ? "Do this in the Órale app on your home screen. A download made here in Safari stays in Safari."
      : s.state === "ready" && !s.speech ? "Listening without signal is off, because Órale closed while starting it. Typing still works, and so does the microphone key on your keyboard."
      : "Offline translations are rougher than the ones you get with signal.";
    $("packProg").classList.toggle("hidden", !busy && !some);
    $("packFill").style.width = (100 * s.got) / s.total + "%";
    $("packGot").textContent = got;
    const go = quiet ? (busy ? "Pause" : some ? "Carry on" : `Get the voice, ${mb(s.voiceSize)} MB`) : { none: `Download ${mb(s.total)} MB`, loading: "Pause", partial: "Carry on" }[s.state] || (s.state === "ready" && !s.speech ? "Try listening again" : "");
    $("packGo").textContent = go;
    $("packGo").classList.toggle("hidden", !go);
    $("packRemove").classList.toggle("hidden", s.state !== "ready" && s.state !== "partial");
    warmUp();
  }
  // Start the models before the first tap, but only when they are about to be needed.
  let warmed = false;
  function warmUp() {
    if (warmed || !talking() || !canTranslate() || !noSignal()) return;
    warmed = true;
    pack().warm(["en", "es"]);
  }
  addEventListener("orale:mode", paintPack);
  addEventListener("orale:pack", () => pack().onchange(paintPack)); // offline.js is a module, so it arrives after this file
  $("packBar").addEventListener("click", () => $("pack").showModal());
  $("packX").addEventListener("click", () => $("pack").close());
  $("pack").addEventListener("click", (e) => e.target === $("pack") && $("pack").close());
  $("packGo").addEventListener("click", () => {
    const s = pack().status;
    if (s.state === "loading" || s.voice === "loading") pack().pause(); else if (s.state === "ready" && s.voice === "ready") pack().retrySpeech(); else pack().download();
  });
  $("packRemove").addEventListener("click", () => { warmed = false; pack().remove(); });

  // ---------- Turns: newest at the bottom, next to the mics ----------
  function toEnd() { $("turns").scrollTop = $("turns").scrollHeight; }
  function addTurn(from, msg) {
    const li = document.createElement("li");
    li.className = "turn from-" + from;
    li.innerHTML = `<p class="t-wait">${esc(msg)}</p>`;
    $("turns").append(li);
    $("talkClear").classList.remove("hidden");
    paintPack();
    toEnd();
    return li;
  }
  function setWait(li, msg, heard) {
    li.innerHTML = (heard ? `<p class="t-heard">${esc(heard)}</p>` : "") + `<p class="t-wait">${esc(msg)}</p>`;
    toEnd();
  }
  function setError(li, msg, heard) {
    li.classList.add("err");
    li.innerHTML = (heard ? `<p class="t-heard">${esc(heard)}</p>` : "") + `<p class="t-err">${esc(msg)}</p>`;
    toEnd();
  }
  const SPK = '<svg class="spk" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16 8.5a5 5 0 0 1 0 7M18.5 6a8.5 8.5 0 0 1 0 12"/></svg>';
  const BIG = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M10 20H4v-6M20 4l-6.5 6.5M4 20l6.5-6.5"/></svg>';
  function setResult(li, from, text, out, source, tu) {
    const [es, en] = from === "en" ? [out, text] : [text, out];
    li.innerHTML = `
      <p class="t-heard" lang="${from}">${esc(text)}</p>
      <p class="t-out${out.length > 90 ? " long" : ""}" lang="${from === "en" ? "es" : "en"}">${esc(out)}</p>
      ${tu ? `<div class="t-tu"><span>Casual: <b lang="es">${esc(tu)}</b></span><button class="t-when" aria-haspopup="dialog">When?</button><button data-say aria-label="Hear the casual version">${SPK}</button></div>` : ""}
      <div class="t-foot"><span class="t-src">${{ phrasebook: "From the phrasebook", claude: "Translated by Claude", offline: "Offline, may be rough" }[source]}</span>
        <span class="t-acts">
          <button class="t-slow" aria-label="Hear the Spanish slowly">Slow</button>
          <button class="t-say" aria-label="Hear the Spanish">${SPK}</button>
          <button class="t-big" aria-label="Show the Spanish big">${BIG}</button>
        </span></div>`;
    li.querySelector(".t-say").addEventListener("click", (e) => window.oraleSay(es, { btn: e.currentTarget }));
    li.querySelector(".t-tu [data-say]")?.addEventListener("click", (e) => window.oraleSay(tu, { btn: e.currentTarget }));
    li.querySelector(".t-when")?.addEventListener("click", window.oraleTip);
    li.querySelector(".t-slow").addEventListener("click", (e) => window.oraleSay(es, { btn: e.currentTarget, slow: true }));
    li.querySelector(".t-big").addEventListener("click", () => window.oraleShow(es, en, from === "en" ? "you" : "they"));
    toEnd();
    if (!li.isConnected) return; // chat was cleared while this was on its way
    history.push({ from, text, out, at: Date.now() });
    if (from === "en") window.oraleSay(es, { btn: li.querySelector(".t-say") });
  }
  $("talkClear").addEventListener("click", () => {
    if (rec) return;
    history = [];
    $("turns").innerHTML = "";
    $("talkClear").classList.add("hidden");
    paintPack();
    window.oraleHush();
  });
  const MESSAGES = {
    origin_not_connected: "The voice server isn't connected yet. Typed phrasebook phrases still work.",
    origin_unreachable: "The voice server didn't answer. Try again in a moment.",
    rate_limited: "That's a lot of requests at once. Wait a minute and try again.",
    busy: "The translator is busy. Try again in a moment.",
  };
  const why = (d, fallback) => MESSAGES[d && d.error] || fallback;

  async function handleText(text, from, li) {
    const m = matchPhrase(text, from), ctx = context();
    const book = () => setResult(li, from, text, m.other, "phrasebook", from === "en" && m.p.tu);
    // Mid-conversation a lone word leans on what was just said ("light": la luz, or ligero?), so Claude gets it.
    if (m && !(m.p.kind === "word" && ctx.length)) return book();
    setWait(li, "Translating…", text);
    const local = canTranslate();
    let r = null;
    if (!(local && noSignal())) {
      r = await server("/translate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, from, me, ctx }) }, local ? 5000 : 25000);
      if (r?.ok && r.d.text) return setResult(li, from, text, r.d.text, "claude");
    }
    if (m) return book();
    if (local) {
      try {
        const out = await pack().mt(text, from, me);
        if (out) return setResult(li, from, text, out, "offline");
      } catch (e) { console.warn("offline translation:", e.message); }
      return setError(li, "The offline translator couldn't do that one. Try saying it another way.", text);
    }
    setError(li, r ? why(r.d, "Translation failed. Try again.") : NO_PACK, text);
  }
  const NO_PACK = "No signal. Next time you're on Wi-Fi, download the offline translator and Talk will work here too.";

  // ---------- Recording: sent as the browser made it (Safari mp4, Chrome webm); the server decodes it ----------
  let rec = null;

  function setRecording(from) {
    document.querySelectorAll(".mic").forEach((b) => {
      const on = b.dataset.from === from;
      b.classList.toggle("rec", on);
      b.disabled = !!from && !on;
      b.querySelector(".m-hint").textContent = on ? b.dataset.stop : b.dataset.hint;
    });
  }

  async function start(from) {
    window.oraleHush(); // or the mic hears the phone talking
    window.oraleSession("auto");
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder)
      return setError(addTurn(from, ""), "This browser can't record audio. Type it instead.");
    // The offline model needs plain sound, kept alongside the recording in case the signal turns out to be no good.
    let sound = null, stream;
    if (canHear()) try { sound = pack().capture(); } catch {}
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch { sound?.end(); return setError(addTurn(from, ""), "Microphone access was blocked. Allow it in your browser settings, or type instead."); }
    sound?.from(stream).catch(() => { sound = null; });
    const chunks = [];
    const mr = new MediaRecorder(stream);
    const li = addTurn(from, from === "en" ? "Listening…" : "Escuchando…");
    const began = Date.now();
    rec = { mr, from, li, timer: setTimeout(stop, MAX_SECONDS * 1000) };
    mr.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    mr.onstop = async () => {
      const plainSound = sound?.end();
      stream.getTracks().forEach((t) => t.stop());
      const audio = new Blob(chunks, { type: mr.mimeType || "audio/mp4" });
      if (Date.now() - began < 600 || !audio.size) return setError(li, "That was too short. Tap, speak, then tap again.");
      setWait(li, "Writing it down…");
      const local = canHear() && plainSound?.length > 8000;
      let d = null, r = null;
      if (!(local && noSignal())) {
        r = await server(`/stt?lang=${from}`, { method: "POST", headers: { "Content-Type": audio.type }, body: audio }, local ? 6000 : 25000);
        if (r?.ok) d = r.d;
      }
      if (!d && local) {
        const peak = plainSound.reduce((a, x) => Math.max(a, Math.abs(x)), 0);
        try { d = { peak, text: peak < 0.01 ? "" : await pack().stt(plainSound, from) }; }
        catch (e) { console.warn("offline speech:", e.message); }
      }
      if (!d) return setError(li, r ? why(r.d, "Speech-to-text failed. Try again.")
        : canTranslate() ? "Can't listen without signal right now. Type it below, or use the microphone key on your keyboard." : NO_PACK);
      if (!d.text) return setError(li, d.peak < 0.01
        ? "The microphone sent silence. Check that no other app is using it, then try again."
        : "Didn't catch anything. Try again, a little closer to the phone.");
      await handleText(d.text, from, li);
    };
    mr.start();
    setRecording(from);
  }
  function stop() {
    if (!rec) return;
    clearTimeout(rec.timer);
    if (rec.mr.state !== "inactive") rec.mr.stop();
    rec = null;
    setRecording(null);
  }

  document.querySelectorAll(".mic").forEach((b) =>
    b.addEventListener("click", () => (rec ? (rec.from === b.dataset.from ? stop() : null) : start(b.dataset.from))));

  document.querySelectorAll("[data-type-from]").forEach((b) =>
    b.addEventListener("click", () => {
      const text = $("talkText").value.trim();
      if (!text) return $("talkText").focus();
      $("talkText").value = "";
      $("talkText").blur();
      handleText(text, b.dataset.typeFrom, addTurn(b.dataset.typeFrom, "Translating…"));
    }));
})();
