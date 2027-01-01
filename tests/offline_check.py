"""Talk with no signal, a weak signal, and no pack. Usage: python tests/offline_check.py [url]
The speech and translation models are faked here (the real pack is 480 MB); tests/offline_engine_check.py runs the real ones."""
import sys, subprocess, time, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "shots"
OUT.mkdir(exist_ok=True)
sys.stdout.reconfigure(encoding="utf-8")
url, server = (sys.argv[1] if len(sys.argv) > 1 else None), None
if not url:
    server = subprocess.Popen([sys.executable, "-m", "http.server", "8769"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1)
    url = "http://localhost:8769/"
API = "https://mx-voice.paulmichaelrenzi.workers.dev/"
fails = []
def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond: fails.append(msg)

# Stands in for the engine: the page, the storage, the microphone path and the worker plumbing stay real.
FAKE_ENGINE = """self.onmessage = ({ data }) => { const { id, op } = data;
  if (op === 'stt') { let p = 0; for (const x of data.audio) p = Math.max(p, Math.abs(x)); self.postMessage({ id, ok: `heard ${data.lang} ${(data.audio.length / 16000).toFixed(0)}s ${p > .01 ? 'sound' : 'silence'}` }); }
  else if (op === 'mt') self.postMessage(data.text.includes('BREAK') ? { id, error: 'boom' } : { id, ok: `[${data.from}${data.me || ''}] ${data.text}` });
  else if (op === 'say') { const n = data.who === 'm' ? 11025 : 22050, b = new DataView(new ArrayBuffer(44 + n * 2)), w = (at, t) => [...t].forEach((c, i) => b.setUint8(at + i, c.charCodeAt(0)));
    w(0, 'RIFF'); b.setUint32(4, 36 + n * 2, true); w(8, 'WAVEfmt '); b.setUint32(16, 16, true); b.setUint16(20, 1, true); b.setUint16(22, 1, true); b.setUint32(24, n, true); b.setUint32(28, n * 2, true); b.setUint16(32, 2, true); b.setUint16(34, 16, true); w(36, 'data'); b.setUint32(40, n * 2, true);
    self.postMessage({ id, ok: b.buffer }); }
  else self.postMessage({ id, ok: null }); };"""
# voice: "" no voice, or "f" or "m".
FILL = """async ([code, voice]) => { const { FILES } = await import('./offline/pack.js'), disk = await import('./offline/store.js');
  for (const f of FILES) if (!f.voice || (voice && ['any', voice].includes(f.voice))) for (const sha of f.sha) await disk.put(sha, f.name === 'engine.js' ? new TextEncoder().encode(code).buffer : new ArrayBuffer(1)); }"""

try:
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        def page(scheme="light", w=390, h=844):
            c = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True, has_touch=True, permissions=["microphone"], color_scheme=scheme)
            p = c.new_page(); p.errs = []; p.on("pageerror", lambda e: p.errs.append(str(e)))
            p.calls = []; p.net = {"mode": "ok"}
            def api(route):
                p.calls.append(route.request.url.removeprefix(API).split("?")[0])
                if p.net["mode"] == "dead": return route.abort()
                if p.net["mode"] == "hang": return None
                if p.net["mode"] == "down": return route.fulfill(status=503, content_type="application/json", body='{"error":"origin_unreachable"}')
                if route.request.url.endswith("/tts"): return route.fulfill(status=200, content_type="audio/mpeg", body=(ROOT / "tests" / "hola.mp3").read_bytes())
                route.fulfill(status=200, content_type="application/json", body='{"text":"from the server"}')
            p.route(API + "**", api)
            p.goto(url); p.wait_for_function("window.oraleOffline && oraleOffline.status.state !== 'checking'")
            p.click(".mode[data-mode=talk]")
            return c, p
        def say(p, text, lang="en"):
            n = p.locator(".turn").count()
            p.fill("#talkText", text); p.click(f"[data-type-from={lang}]")
            t = time.time()
            p.wait_for_function(f"document.querySelectorAll('.turn').length === {n + 1} && document.querySelector('.turn:last-child .t-out, .turn:last-child .t-err')", timeout=15000)
            last = p.locator(".turn").last
            err = last.locator(".t-err")
            return (err.inner_text() if err.count() else last.locator(".t-out").inner_text()), (last.locator(".t-src").inner_text() if last.locator(".t-src").count() else ""), time.time() - t
        def speak(p, lang="en"):
            n = p.locator(".turn").count()
            p.click(f".mic[data-from={lang}]"); p.wait_for_selector(".mic.rec"); p.wait_for_timeout(1500); p.click(f".mic[data-from={lang}]")
            p.wait_for_function(f"document.querySelectorAll('.turn').length === {n + 1} && document.querySelector('.turn:last-child .t-out, .turn:last-child .t-err')", timeout=20000)
            last = p.locator(".turn").last
            return last.inner_text()

        # ---- no pack ----
        c, p = page()
        check(p.inner_text("#packBar").split("\n")[0] == "Make Talk work without signal", "without the pack, Talk offers it")
        p.screenshot(path=str(OUT / "20-offline-offer.png"))
        p.click("#packBar"); check(p.is_visible("#pack") and p.inner_text("#packGo") == "Download 545 MB", f"the sheet says the size ({p.inner_text('#packGo')})")
        p.wait_for_timeout(300); p.screenshot(path=str(OUT / "21-offline-sheet.png")); p.click("#packX")
        check(not p.is_visible("#pack"), "the sheet closes")
        p.net["mode"] = "dead"; c.set_offline(True)
        out, src, _ = say(p, "The pump is making a noise")
        check("No signal" in out and "Wi-Fi" in out, f"no signal and no pack says what to do ({out!r})")
        out, src, _ = say(p, "¿Hay un cajero por aquí?", "es")
        check(src == "From the phrasebook", "phrasebook lines still work with neither")
        check("No signal" in p.inner_text("#packBar"), "the bar says there is no signal")
        check(not p.errs, f"no JS errors {p.errs}"); p.unroute_all(behavior="ignoreErrors"); c.close()

        # ---- pack on board ----
        c, p = page()
        p.evaluate(FILL, [FAKE_ENGINE, "f"]); p.reload(); p.wait_for_function("window.oraleOffline?.ready()"); p.click(".mode[data-mode=talk]")
        check(p.inner_text("#packBar").strip() == "Ready to work without signal", "with the pack, Talk says it is ready")
        out, src, _ = say(p, "The pump is making a noise")
        check(out == "from the server" and src == "Translated by Claude", "with signal Claude still does it")
        check(not p.is_visible("#packBar"), "the bar gets out of the way of a conversation")
        c.set_offline(True); p.click("[data-me=f]"); p.calls.clear()
        out, src, s = say(p, "The pump is making a noise")
        check(out == "[enf] The pump is making a noise" and src == "Offline, may be rough" and s < 2 and not p.calls, f"signal gone mid-conversation: done on the phone at once, and labelled ({out!r}, {src!r}, {s:.1f} s, calls {p.calls})")
        p.wait_for_selector(".turn:last-child .t-say.playing", timeout=4000); check(not p.calls, f"and said out loud by the phone itself ({p.calls})")
        p.wait_for_selector(".turn:last-child .t-say:not(.playing)", timeout=4000)
        check("No signal" in p.inner_text("#packBar"), "the bar says there is no signal")
        got = speak(p, "es")
        check("heard es" in got and "sound" in got and "[esf]" in got and not p.calls, f"speech with no signal goes mic -> phone -> translation ({got!r})")
        p.screenshot(path=str(OUT / "22-offline-talk.png"))
        out, _, _ = say(p, "BREAK it"); check("couldn't do that one" in out, "an offline failure says so")
        c.set_offline(False); p.wait_for_function("!document.querySelector('#packBar:not(.hidden)')")
        out, src, _ = say(p, "Back again"); check(src == "Translated by Claude", "signal back: Claude again"); p.wait_for_timeout(800)

        # The phone claims to be online, but nothing answers (Akumal Pueblo).
        p.net["mode"] = "hang"; p.calls.clear()
        out, src, s = say(p, "The water is off")
        check(src == "Offline, may be rough" and 4.5 < s < 7, f"a signal too weak to answer: 5 seconds, then the phone does it ({s:.1f} s)")
        out, src, s2 = say(p, "The power is off")
        check(s2 < 2 and p.calls == ["translate"], f"and the next line does not wait again ({s2:.1f} s)")
        p.evaluate("dispatchEvent(new Event('online'))"); p.net["mode"] = "down"; p.calls.clear()
        out, src, s = say(p, "Is the server up?")
        check(src == "Offline, may be rough" and s < 2, "our own server being down falls back too")
        got = speak(p, "en"); check("heard en" in got and p.calls.count("stt") == 1, f"speech falls back the same way ({got!r})")

        # A crash while a model loads leaves its note behind.
        p.add_init_script("if ((sessionStorage.crashed ??= 0) < 2) { sessionStorage.crashed++; localStorage.setItem('orale:loading', '1'); }")
        p.reload(); p.wait_for_function("window.oraleOffline?.ready()"); p.click(".mode[data-mode=talk]"); p.net["mode"] = "dead"; c.set_offline(True)
        check(p.evaluate("oraleOffline.canHear() && localStorage.getItem('orale:tight') === '1'"), "after one crash, one model at a time")
        got = speak(p, "es"); check("[esf] heard es" in got, f"which still hears and translates ({got!r})")
        c.set_offline(False); p.reload(); p.wait_for_function("window.oraleOffline?.ready()"); p.click(".mode[data-mode=talk]"); c.set_offline(True)
        check(not p.evaluate("oraleOffline.canHear()"), "after a second crash, offline listening is off")
        got = speak(p, "en"); check("microphone key on your keyboard" in got, f"and it says what to do instead ({got!r})")
        out, src, _ = say(p, "Still works typed"); check(out.startswith("[en"), "typing still translates")
        p.click("#packBar"); p.click("#packGo"); check(p.evaluate("oraleOffline.canHear()"), "listening can be switched back on"); 
        p.wait_for_timeout(300); p.screenshot(path=str(OUT / "23-offline-ready.png"))
        p.click("#packRemove"); p.wait_for_function("oraleOffline.status.state === 'none'"); check(True, "the pack can be removed")
        check(not p.errs, f"no JS errors {p.errs}"); p.unroute_all(behavior="ignoreErrors"); c.close()

        # ---- a phone that got the pack before the voice existed ----
        c, p = page()
        p.evaluate(FILL, [FAKE_ENGINE, ""])
        p.evaluate("""async (code) => { const { FILES } = await import('./offline/pack.js'), d = await import('./offline/store.js'); await d.del(FILES.find(f => f.name === 'engine.js').sha[0]);
          await d.put('old', new TextEncoder().encode(code).buffer); localStorage.setItem('orale:engine', 'old'); }""", FAKE_ENGINE)
        slow = []; p.route("**/offline/engine.js", lambda r: slow.append(r))
        p.reload(); p.wait_for_function("window.oraleOffline?.ready()"); p.click(".mode[data-mode=talk]"); c.set_offline(True)
        out, src, _ = say(p, "The pump is making a noise"); check(out == "[en] The pump is making a noise" and not p.evaluate("oraleOffline.canSay()"), f"an older pack goes on translating while it updates ({out!r})")
        c.set_offline(False); p.unroute("**/offline/engine.js"); p.reload(); p.wait_for_function("window.oraleOffline?.ready()"); p.click(".mode[data-mode=talk]")
        p.wait_for_function("(async () => { const { FILES } = await import('./offline/pack.js'), d = await import('./offline/store.js'); return (await d.keys()).includes(FILES.find(f => f.name === 'engine.js').sha[0]); })()")
        check("Hear it without signal" in p.inner_text("#packBar"), f"and offers the voice ({p.inner_text('#packBar')!r})"); p.screenshot(path=str(OUT / "25-voice-offer.png"))
        p.click("#packBar"); check(p.inner_text("#packGo") == "Get the voice, 65 MB", f"65 MB, not the whole pack ({p.inner_text('#packGo')})"); p.wait_for_timeout(300); p.screenshot(path=str(OUT / "26-voice-sheet.png"))
        held = []; p.route("**/huggingface.co/**", lambda r: held.append(r)); p.click("#packGo"); p.wait_for_function("oraleOffline.status.voice === 'loading' && oraleOffline.status.got > 1e6")
        check(p.evaluate("oraleOffline.ready()") and p.inner_text("#packGo") == "Pause", "the translator stays on while the voice comes"); p.screenshot(path=str(OUT / "27-voice-loading.png"))
        p.click("#packGo"); p.wait_for_function("oraleOffline.status.voice === 'none'"); check(p.evaluate("oraleOffline.ready()") and p.inner_text("#packGo") == "Carry on", "paused, nothing is lost")
        # ---- it has her voice, and then man is picked ----
        p.unroute("**/huggingface.co/**"); p.evaluate(FILL, [FAKE_ENGINE, "f"]); p.evaluate("document.querySelector('#pack').close()"); p.reload(); p.wait_for_function("window.oraleOffline?.canSay()"); p.click(".mode[data-mode=talk]")
        SIZE = "async (t) => (await oraleOffline.say(t)).byteLength"; her = p.evaluate(SIZE, "Hola"); check(p.evaluate("oraleOffline.speaker()") == "f", "nobody picked: her voice")
        p.click("[data-me=m]"); p.wait_for_function("oraleOffline.status.stand"); got = p.inner_text("#packBar")
        check("still a woman's voice" in got and p.evaluate(SIZE, "Hola") == her, f"picked man: until his voice is here hers stands in, and the app says so ({got!r})"); p.screenshot(path=str(OUT / "28-his-voice-offer.png"))
        p.click("#packBar"); check(p.inner_text("#packGo") == "Get the voice, 78 MB", f"his voice alone is offered ({p.inner_text('#packGo')})"); p.wait_for_timeout(300); p.screenshot(path=str(OUT / "29-his-voice-sheet.png")); p.click("#packX")
        p.evaluate(FILL, [FAKE_ENGINE, "m"]); p.click("[data-me=f]"); p.click("[data-me=m]"); p.wait_for_function("oraleOffline.speaker() === 'm'"); him = p.evaluate(SIZE, "Hola")
        p.click("[data-me=f]"); p.wait_for_function("oraleOffline.speaker() === 'f'"); check(him != her and p.evaluate(SIZE, "Hola") == her, "with both on the phone, each speaks when picked")
        check(not p.errs, f"no JS errors {p.errs}"); p.unroute_all(behavior="ignoreErrors"); c.close()

        # ---- half downloaded, dark, narrow ----
        c, p = page("dark", 360, 740)
        p.evaluate("async () => { const { FILES } = await import('./offline/pack.js'), d = await import('./offline/store.js'); for (const sha of FILES.find(f => f.name === 'canary/encoder.onnx').sha) await d.put(sha, new ArrayBuffer(1)); }")
        p.route("**/huggingface.co/**", lambda r: None); p.route("**/offline/*.wasm", lambda r: None); p.reload(); p.wait_for_function("window.oraleOffline?.status.state === 'partial'"); p.click(".mode[data-mode=talk]")
        check("133 of 545 MB" in p.inner_text("#packBar"), f"a stopped download shows how far it got ({p.inner_text('#packBar')!r})")
        p.click("#packBar"); p.click("#packGo"); p.wait_for_timeout(500)
        check(p.inner_text("#packGo") == "Pause", "Carry on turns into Pause"); p.screenshot(path=str(OUT / "24-offline-loading-dark.png"))
        p.click("#packGo"); p.wait_for_function("oraleOffline.status.state === 'partial'"); check(p.inner_text("#packGo") == "Carry on", "Pause pauses and keeps what it has")
        check(p.evaluate("document.documentElement.scrollWidth <= innerWidth"), "nothing overflows at 360px"); check(not p.errs, f"no JS errors {p.errs}")
        p.unroute_all(behavior="ignoreErrors"); b.close()
finally:
    if server: server.terminate()
print("\nALL PASS" if not fails else f"\n{len(fails)} FAILED")
sys.exit(1 if fails else 0)
