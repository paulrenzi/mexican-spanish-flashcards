"""Things only an iPhone does, imitated: speech that is silently dropped, and the blur iOS lays over the top of a home screen app.
Usage: python tests/iphone_check.py [url]"""
import sys, subprocess, time, pathlib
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

# A phone voice with the iPhone's habits: deaf for 50 ms after cancel(), silent until a tap has made it speak once,
# and (when told to) stuck on a line, or refusing the voice the page picked. __heard is what came out of the speaker.
PHONE = """Object.defineProperty(navigator, 'standalone', { value: true });
  window.__heard = []; window.__stick = 0; window.__badVoice = false; window.__types = [];
  Object.defineProperty(navigator, 'audioSession', { value: { set type(t) { __types.push(t); }, get type() { return __types.at(-1); } } });
  (() => { let cur = null, deaf = 0, open = false; const mx = { lang: 'es-MX', name: 'Paulina', localService: true };
    window.SpeechSynthesisUtterance = class { constructor(t) { this.text = t; this.volume = 1; } };
    Object.defineProperty(window, 'speechSynthesis', { value: { get speaking() { return !!cur; }, pending: false, getVoices: () => [mx], addEventListener() {}, resume() {},
      cancel() { cur = null; deaf = performance.now() + 50; },
      speak(u) { if (performance.now() < deaf || cur) return; if (!open && !navigator.userActivation?.isActive && !window.event) return; open = true;
        if (window.__stick-- > 0) { cur = u; return; } if (window.__badVoice && u.voice) return;
        cur = u; setTimeout(() => { if (cur !== u) return; u.onstart?.(); if (u.volume) __heard.push(u.text); }, 20); setTimeout(() => { if (cur === u) { cur = null; u.onend?.(); } }, 400); } } }); })();"""
try:
    with sync_playwright() as pw:
        b = pw.webkit.launch()
        def page(scheme="light"):
            c = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, color_scheme=scheme)
            p = c.new_page(); p.errs = []; p.on("pageerror", lambda e: p.errs.append(str(e))); p.add_init_script(PHONE)
            p.route("https://mx-voice.paulmichaelrenzi.workers.dev/**", lambda r: r.fulfill(status=200, content_type="application/json", body='{"text":"¿Esto es una toronja?"}'))
            p.goto(url); p.wait_for_selector(".topic"); return c, p
        SAY = "¿Esto es una toronja?"
        c, p = page()
        p.click(".mode[data-mode=talk]")
        p.fill("#talkText", "Is this a grapefruit?"); p.click("[data-type-from=en]"); p.wait_for_selector(".t-say"); p.wait_for_timeout(300)
        check(p.evaluate("__heard") == [SAY], f"a translation is read out when it arrives ({p.evaluate('__heard')})")
        def fresh(js=""): p.wait_for_timeout(600); p.evaluate("__heard.length = 0; " + js)
        def heard(want=1, ms=6000):
            try: p.wait_for_function(f"__heard.length >= {want}", timeout=ms)
            except Exception: pass
            p.wait_for_timeout(300); return p.evaluate("__heard")
        fresh(); p.evaluate("document.querySelector('.t-say').click(); setTimeout(() => document.querySelector('.t-say').click(), 150)")
        check(heard(2) == [SAY] * 2, "the speaker works while it is still talking")
        fresh(); p.evaluate("document.querySelector('.t-slow').click(); document.querySelector('.t-say').click()")
        check(heard() == [SAY], "two quick taps: the last one plays, once")
        fresh("__stick = 1"); p.click(".t-say")
        check(heard() == [SAY] and not p.is_visible("#toast"), "a stuck voice is restarted by itself")
        fresh("__badVoice = true"); p.click(".t-say")
        check(heard() == [SAY], "a voice that will not speak is swapped for the phone's own")
        p.wait_for_timeout(300); p.evaluate("__stick = 9"); p.click(".t-say"); p.wait_for_selector("#toast:not(.hidden)", timeout=9000)
        check("didn't start" in p.inner_text("#toast"), "if it still fails, the app says so"); p.screenshot(path=str(OUT / "31-iphone-toast.png"))
        check(p.evaluate("__types.at(-1)") == "playback", "speech goes to the loudspeaker")
        p.evaluate("__stick = 0; speechSynthesis.cancel()"); p.wait_for_timeout(100); n = p.evaluate("__heard.length")
        p.evaluate("oraleSpeak('hola'); oraleHush()"); p.wait_for_timeout(1900)
        check(p.evaluate("__heard.length") == n, "hushed before recording, it stays quiet")
        check(not p.errs, f"no JS errors {p.errs}"); c.close()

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
