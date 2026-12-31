// Talk: say it in English or Spanish, see it in the other. Mic -> Parakeet on our server (/stt) -> exact phrasebook match or Claude (/translate).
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
      add("es", norm(es), p, en);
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
  }));
  paintMe();

  // ---------- Turns: newest at the bottom, next to the mics ----------
  function toEnd() { $("turns").scrollTop = $("turns").scrollHeight; }
  function addTurn(from, msg) {
    const li = document.createElement("li");
    li.className = "turn from-" + from;
    li.innerHTML = `<p class="t-wait">${esc(msg)}</p>`;
    $("turns").append(li);
    $("talkClear").classList.remove("hidden");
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
  function setResult(li, from, text, out, source) {
    const [es, en] = from === "en" ? [out, text] : [text, out];
    li.innerHTML = `
      <p class="t-heard" lang="${from}">${esc(text)}</p>
      <p class="t-out${out.length > 90 ? " long" : ""}" lang="${from === "en" ? "es" : "en"}">${esc(out)}</p>
      <div class="t-foot"><span class="t-src">${source === "phrasebook" ? "From the phrasebook" : "Translated by Claude"}</span>
        <span class="t-acts">
          <button class="t-slow" aria-label="Hear the Spanish slowly">Slow</button>
          <button class="t-say" aria-label="Hear the Spanish">${SPK}</button>
          <button class="t-big" aria-label="Show the Spanish big">${BIG}</button>
        </span></div>`;
    li.querySelector(".t-say").addEventListener("click", () => window.oraleSpeak(es));
    li.querySelector(".t-slow").addEventListener("click", () => window.oraleSpeak(es, 0.55));
    li.querySelector(".t-big").addEventListener("click", () => window.oraleShow(es, en, from === "en" ? "you" : "they"));
    toEnd();
    if (!li.isConnected) return; // chat was cleared while this was on its way
    history.push({ from, text, out, at: Date.now() });
    if (from === "en") window.oraleSpeak(es);
  }
  $("talkClear").addEventListener("click", () => {
    if (rec) return;
    history = [];
    $("turns").innerHTML = "";
    $("talkClear").classList.add("hidden");
    window.speechSynthesis?.cancel();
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
    const book = () => setResult(li, from, text, m.other, "phrasebook");
    // Mid-conversation a lone word leans on what was just said ("light": la luz, or ligero?), so Claude gets it.
    if (m && !(m.p.kind === "word" && ctx.length)) return book();
    setWait(li, "Translating…", text);
    let r, d;
    try {
      r = await fetch(API + "/translate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, from, me, ctx }) });
      d = await r.json();
    } catch { return m ? book() : setError(li, "No connection to the translator.", text); }
    if (!r.ok || !d.text) return m ? book() : setError(li, why(d, "Translation failed. Try again."), text);
    setResult(li, from, text, d.text, "claude");
  }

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
    window.speechSynthesis?.cancel(); // or the mic hears the phone talking
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder)
      return setError(addTurn(from, ""), "This browser can't record audio. Type it instead.");
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch { return setError(addTurn(from, ""), "Microphone access was blocked. Allow it in your browser settings, or type instead."); }
    const chunks = [];
    const mr = new MediaRecorder(stream);
    const li = addTurn(from, from === "en" ? "Listening…" : "Escuchando…");
    const began = Date.now();
    rec = { mr, from, li, timer: setTimeout(stop, MAX_SECONDS * 1000) };
    mr.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    mr.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      const audio = new Blob(chunks, { type: mr.mimeType || "audio/mp4" });
      if (Date.now() - began < 600 || !audio.size) return setError(li, "That was too short. Tap, speak, then tap again.");
      setWait(li, "Writing it down…");
      let r, d;
      try { r = await fetch(`${API}/stt?lang=${from}`, { method: "POST", headers: { "Content-Type": audio.type }, body: audio }); d = await r.json(); }
      catch { return setError(li, "No connection to speech-to-text."); }
      if (!r.ok) return setError(li, why(d, "Speech-to-text failed. Try again."));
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
