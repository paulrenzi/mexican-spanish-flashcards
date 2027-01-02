"""Things only an iPhone does, imitated: sound that only a tap may start, and the blur iOS lays over the top of a home screen app.
Usage: python tests/iphone_check.py [url]"""
import json, sys, subprocess, time, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "shots"; OUT.mkdir(exist_ok=True)
sys.stdout.reconfigure(encoding="utf-8")
url, server = (sys.argv[1] if len(sys.argv) > 1 else None), None
if not url:
    server = subprocess.Popen([sys.executable, "-m", "http.server", "8773"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1); url = "http://localhost:8773/"
fails = []
def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond: fails.append(msg)

# Paul's phone: its built-in speech never makes a sound or an error, and an <audio> element plays only once a tap has played it.
# __played is every real sound (not the silent clip) that started, with where the tap permission came from.
TTS = "https://mx-voice.paulmichaelrenzi.workers.dev/**"
PHONE = """Object.defineProperty(navigator, 'standalone', { value: true });
  window.__played = []; window.__types = []; window.__refuse = 0; window.__mute = 0; window.__phoneVoice = 0; window.__delay = 400;
  { const f = window.fetch; window.fetch = (u, o) => (/tts$/.test(u) ? new Promise((ok) => setTimeout(ok, __delay)) : Promise.resolve()).then(() => f(u, o)); }
  Object.defineProperty(navigator, 'audioSession', { value: { set type(t) { __types.push(t); }, get type() { return __types.at(-1); } } });
  window.SpeechSynthesisUtterance = class { constructor(t) { this.text = t; } };
  Object.defineProperty(window, 'speechSynthesis', { value: { speaking: false, pending: false, getVoices: () => [], addEventListener() {}, cancel() {}, resume() {}, speak() { __phoneVoice++; } } });
  (() => { const ok = new WeakSet(), sizes = new Map(), make = URL.createObjectURL.bind(URL); URL.createObjectURL = (b) => { const u = make(b); sizes.set(u, b.size); return u; };
    Object.defineProperty(HTMLMediaElement.prototype, 'src', { get() { return this.__src || ''; }, set(u) { this.__src = u; } }); // nothing is decoded here; render_check.py plays a real one
    let tap = 0; addEventListener('pointerup', () => (tap = performance.now()), true); addEventListener('click', () => (tap = performance.now()), true);
    HTMLMediaElement.prototype.play = function () {
      if (performance.now() - tap < 900) ok.add(this);
      if (!ok.has(this) || __refuse-- > 0) return Promise.reject(new DOMException('no tap', 'NotAllowedError'));
      const src = this.src, el = this, real = sizes.get(src) !== 4454;
      if (__mute > 0 && real) { __mute--; return Promise.resolve(); }
      clearTimeout(el.__t); el.__on = src;
      const from = performance.now();
      Object.defineProperty(el, 'currentTime', { configurable: true, get: () => (el.__on ? (performance.now() - from) / 1000 : 0), set() {} });
      if (real) __played.push({ size: sizes.get(src), rate: el.playbackRate });
      setTimeout(() => el.__on === src && el.dispatchEvent(new Event('timeupdate')), 60);
      el.__t = setTimeout(() => { if (el.__on === src) { el.__on = null; el.dispatchEvent(new Event('ended')); } }, real ? 1500 : 100);
      return Promise.resolve(); };
    HTMLMediaElement.prototype.pause = function () { clearTimeout(this.__t); this.__on = null; }; })();"""
try:
    with sync_playwright() as pw:
        b = pw.webkit.launch()
        def page(scheme="light", book=False):
            c = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, color_scheme=scheme, service_workers="block")
            p = c.new_page(); p.errs = []; p.on("pageerror", lambda e: p.errs.append(str(e))); p.add_init_script(PHONE)
            p.net = {"tts": 200, "asked": [], "who": [], "log": []}
            def api(r):
                path, body = r.request.url.rsplit("/", 1)[1], r.request.post_data
                if path == "tts":
                    p.net["asked"].append(json.loads(body)["text"]); p.net["who"].append(json.loads(body)["me"])
                    return r.fulfill(status=200, content_type="audio/mpeg", body=b"x" * 9000) if p.net["tts"] == 200 else r.fulfill(status=502, content_type="application/json", body='{"error":"tts_failed"}')
                if path == "played": p.net["log"].append(json.loads(body)); return r.fulfill(status=200, content_type="application/json", body="{}")
                r.fulfill(status=200, content_type="application/json", body='{"text":"¿Esto es una toronja?"}')
            p.route(TTS, api)
            if not book: p.route("**/audio/**", lambda r: r.abort())
            p.goto(url); p.wait_for_selector(".topic"); return c, p
        state = lambda p, sel: p.evaluate("(s) => { const b = document.querySelector(s); return b.classList.contains('busy') ? 'busy' : b.classList.contains('playing') ? 'playing' : ''; }", sel)
        is_ = lambda p, sel, want, ms=6000: p.wait_for_function("([s, w]) => { const b = document.querySelector(s); return (b.classList.contains('busy') ? 'busy' : b.classList.contains('playing') ? 'playing' : '') === w; }", arg=[sel, want], timeout=ms)
        look = lambda p, sel: p.evaluate("(s) => { const b = document.querySelector(s), a = getComputedStyle(b, '::after'); return [getComputedStyle(b).backgroundColor, a.animationName, a.content]; }", sel)
        c, p = page()
        p.click(".mode[data-mode=talk]")
        p.fill("#talkText", "Is this a grapefruit?"); p.click("[data-type-from=en]"); p.wait_for_selector(".t-say")
        is_(p, ".t-say", "playing"); check(p.evaluate("__played.length") == 1, "a translation is read out when it arrives, with its speaker lit up")
        p.screenshot(path=str(OUT / "31-iphone-playing.png"))
        is_(p, ".t-say", ""); p.wait_for_timeout(250); idle = look(p, ".t-say")
        p.click(".t-say"); is_(p, ".t-say", "playing"); p.wait_for_timeout(250); lit = look(p, ".t-say")
        check(p.evaluate("__played.length") == 2 and lit[0] != idle[0] and lit[1] == "bars" and idle[2] == "none", f"tapped, the speaker plays, changes colour and shows moving bars ({idle} -> {lit})")
        check(len(p.net["asked"]) == 1, "the same line is fetched only once")
        p.click(".t-say"); check(state(p, ".t-say") == "" and p.evaluate("__played.length") == 2, "tapped while playing, it stops")
        p.click(".t-slow"); is_(p, ".t-slow", "playing"); check(abs(p.evaluate("__played.at(-1).rate") - .7) < .01, "Slow plays the same sound slower")
        p.click(".t-say"); check(state(p, ".t-slow") == "" and state(p, ".t-say") == "playing", "a second button takes over from the first"); p.click(".t-say")
        p.wait_for_timeout(1200); p.fill("#talkText", "Something new"); p.click("[data-type-from=en]"); p.evaluate("oraleHush()"); p.wait_for_timeout(1500)
        n = p.evaluate("__played.length"); p.evaluate("__mute = 1"); p.click(".turn:last-child .t-say"); p.wait_for_timeout(3000)
        check(p.evaluate("__played.length") == n + 1, "a sound that does not start is tried again by itself"); p.wait_for_timeout(1600)
        p.evaluate("__mute = 9"); p.click(".turn:last-child .t-say"); p.wait_for_selector("#toast:not(.hidden)", timeout=9000)
        check("didn't play" in p.inner_text("#toast") and state(p, ".turn:last-child .t-say") == "", "if it still fails, the app says so and the button goes back")
        check([x["ok"] for x in p.net["log"]] == [True, False] and p.net["log"][1]["app"] == "app" and "text" not in p.net["log"][1], f"the first success and each failure are logged, without the words ({p.net['log'][-1:]})")
        check(p.evaluate("__types.at(-1)") == "playback" and p.evaluate("__phoneVoice") == 0, "sound goes to the loudspeaker, and the phone's own voice is left alone")
        check(not p.errs, f"no JS errors {p.errs}"); c.close()

        c, p = page(); p.evaluate("__delay = 1500")
        for sel, name in (("[data-say]:not(.word)", "a phrase"), (".word", "a word")):
            if not p.locator(sel).first.is_visible(): p.click("#toggleAll")
            n = p.evaluate("__played.length"); p.locator(sel).first.click(); p.wait_for_timeout(150); s1, l1 = state(p, sel), look(p, sel)
            if name == "a phrase": p.screenshot(path=str(OUT / "32-iphone-busy.png"))
            is_(p, sel, "playing"); p.screenshot(path=str(OUT / f"32-iphone-playing-{name[2:]}.png"))
            check(s1 == "busy" and l1[1] == "spin" and p.evaluate("__played.length") == n + 1, f"{name}: spins at once, then plays even when the sound takes 1.5 s to come"); is_(p, sel, "")
        p.locator("[data-show]").first.click(); is_(p, "#showSay", "playing"); p.wait_for_timeout(300); p.screenshot(path=str(OUT / "33-iphone-show.png"))
        is_(p, "#showSay", ""); p.click("#showSay"); is_(p, "#showSay", "playing"); check(p.is_visible("#show"), "shown big, it speaks, and its own speaker plays it again"); p.click(".show-hint")
        check(not p.is_visible("#show"), "a tap anywhere else closes it")
        p.click(".mode[data-mode=cards]"); p.click("#speakBtn"); is_(p, "#speakBtn", "playing"); check(True, "the Practice speaker plays"); p.wait_for_timeout(300); p.screenshot(path=str(OUT / "34-iphone-practice.png"))
        p.net["tts"] = 502; p.click(".mode[data-mode=list]"); p.locator(".word").nth(1).click(); p.wait_for_selector("#toast:not(.hidden)", timeout=9000)
        check("voice server" in p.inner_text("#toast"), f"a server problem is named ({p.inner_text('#toast')})"); check(not p.errs, f"no JS errors {p.errs}"); c.close()

        c, p = page(book=True)
        try: p.wait_for_function("window.oraleBook('f') > 900", timeout=30000); got = p.evaluate("oraleBook('f')")
        except Exception: got = 0
        check(got > 900, f"the phrasebook's recordings arrive by themselves ({got})")
        p.route("**/*", lambda r: r.abort()); p.click("[data-say]:not(.word)"); is_(p, "[data-say]:not(.word)", "playing"); check(not p.net["asked"], "then phrases play with no signal and no server")
        n = p.evaluate("__played.length"); p.fill("#search", "y tu"); p.click(".casual [data-say]"); is_(p, ".casual [data-say]", "playing"); check(p.evaluate("__played.length") > n and not p.net["asked"], "and so do their casual versions"); c.close()

        # Man or woman, picked in Talk, is also whose voice speaks: on both screens, in the recordings and from the server.
        c, p = page(book=True); loads = []; p.on("request", lambda r: loads.append(r.url) if "/audio/" in r.url else None)
        LINE = "[data-say]:not(.word)"; played = lambda: p.evaluate("__played.at(-1).size"); p.wait_for_function("oraleBook('f') > 900", timeout=30000)
        p.click(LINE); is_(p, LINE, "playing"); f1 = played(); p.click(LINE); f_only = p.evaluate("oraleBook('m')") == 0
        p.click(".mode[data-mode=talk]"); p.click("[data-me=m]"); p.wait_for_function("oraleBook('m') > 900", timeout=30000); check(f_only and len([u for u in loads if "-m.bin" in u]) == 1, "the man's recordings are fetched when man is picked, not before")
        p.click(".mode[data-mode=list]"); p.click(LINE); is_(p, LINE, "playing"); m1 = played(); p.click(LINE); check(m1 != f1, f"picked man: the same phrase is a different recording ({f1} -> {m1} bytes)")
        p.evaluate("oraleSay('Una frase nueva.')"); p.wait_for_timeout(900); p.click(".mode[data-mode=talk]"); p.click("[data-me=f]"); p.evaluate("oraleSay('Una frase nueva.')"); p.wait_for_timeout(900)
        check(p.net["who"] == ["m", "f"], f"a new line is asked for in the picked voice, and again after changing it ({p.net['who']})")
        p.click(".mode[data-mode=list]"); p.click(LINE); is_(p, LINE, "playing"); check(played() == f1, "picked woman: her recording again"); p.click(LINE)
        check(p.evaluate("['m', 'f', ''].map(w => oraleSpell('Estoy perdido / perdida', w))") == ["Estoy perdido", "Estoy perdida", "Estoy perdido, perdida"], "he says perdido, she says perdida")
        p.evaluate("localStorage.setItem('orale:me', 'm')"); p.reload(); p.wait_for_function("window.oraleBook?.('m') > 900", timeout=30000); check(p.evaluate("oraleBook('f')") == 0, "opened again, it is still his voice, from the phone"); check(not p.errs, f"no JS errors {p.errs}"); c.close()

        # The blur reached 84px down on the 844px iPhone (47 of status bar + 37). There is no status bar here, so set it.
        INSET = ".app { --top: 84px !important; }"
        TOPS = """() => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), out = []; for (let n; (n = w.nextNode());) { if (!n.data.trim()) continue; const e = n.parentElement; if (!e.checkVisibility() || /SCRIPT|STYLE/.test(e.tagName)) continue;
          const r = document.createRange(); r.selectNodeContents(n); const b = r.getBoundingClientRect(); if (b.height && b.top < 84 && b.bottom > 0) out.push(n.data.trim().slice(0, 30)); } return out; }"""
        BG = "getComputedStyle(document.body).backgroundColor + ' ' + getComputedStyle(document.body, '::before').backgroundColor"
        for scheme in ("light", "dark"):
            c, p = page(scheme); p.add_style_tag(content=INSET)
            for mode in ("list", "talk", "cards"):
                p.click(f".mode[data-mode={mode}]"); p.wait_for_timeout(350)
                got, bg = p.evaluate(TOPS), p.evaluate(BG)
                a, z = bg.split(") "); check(not got and a + ")" == z, f"{scheme} {mode}: no text under the blur {got}, page and bar are one colour ({bg})")
                p.screenshot(path=str(OUT / f"30-iphone-{scheme}-{mode}.png"))
            p.click(".mode[data-mode=list]"); p.mouse.move(200, 400); p.evaluate("scrollTo(0, 500)"); p.wait_for_timeout(300)
            check(p.evaluate("document.querySelector('.search').getBoundingClientRect().top") == 84, "scrolled, the search box sticks below the blur")
            p.screenshot(path=str(OUT / f"30-iphone-{scheme}-scrolled.png")); p.evaluate("scrollTo(0, 0)")
            p.click("#catBtn"); p.wait_for_timeout(350);
            check(p.evaluate("document.querySelector('.cats-top h2').getBoundingClientRect().top") >= 84, "the situations title is below the blur"); last = p.evaluate("Math.max(...[...document.querySelectorAll('.cat')].map(c => c.getBoundingClientRect().bottom))"); cut = p.evaluate("[...document.querySelectorAll('.cat')].filter(c => c.scrollHeight > c.clientHeight + 1).map(c => c.dataset.cat)")
            check(last <= 844 and not cut, f"all 13 situations fit, whole ({last:.0f} of 844, cut: {cut})"); p.screenshot(path=str(OUT / f"30-iphone-{scheme}-cats.png")); c.close()
        b.close()
finally:
    if server: server.terminate()
print("\nALL PASS" if not fails else f"\n{len(fails)} FAILED")
sys.exit(1 if fails else 0)
