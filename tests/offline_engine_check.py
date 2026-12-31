"""The real offline models, with the network cut. Usage: python tests/offline_engine_check.py [webkit|chromium] [url]
WebKit is the iPhone's engine. The first run downloads the 480 MB pack into tests/.pack-<browser>; later runs reuse it."""
import difflib, re, sys, time, unicodedata, threading, http.server, functools, base64, wave, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8")
args = sys.argv[1:]
B = args.pop(0) if args and args[0] in ("webkit", "chromium") else "webkit"
PORT = {"webkit": 8771, "chromium": 8772}[B]
hang = threading.Event()
class Site(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".wasm": "application/wasm"}
    def log_message(self, *a): pass
    def end_headers(self): self.send_header("Cache-Control", "no-store"); super().end_headers()
    def do_GET(self):
        if hang.is_set(): time.sleep(20)
        try: super().do_GET()
        except OSError: pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Site, directory=ROOT))
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = args[0] if args else f"http://localhost:{PORT}/"
fails = []
def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg, flush=True)
    if not cond: fails.append(msg)

MT = [ # line, from, I am, what must and must not be in the answer
    ("Un café sin leche, por favor.", "es", "", ["without milk"], []), ("No coma nada en doce horas.", "es", "", ["12|twelve"], []),
    ("Aguas con el tope.", "es", "", ["speed bump"], ["water"]), ("Está lejos.", "es", "", ["far"], ["?"]),
    ("Tengo una cruda horrible.", "es", "", ["hangover"], ["raw"]), ("¿Dónde está el cloro?", "es", "", ["bleach|chlorine"], []),
    ("There's a scorpion in the shower.", "en", "", ["alacrán", "regadera"], ["ducha"]), ("Can I get the check when you get a chance?", "en", "", ["cuenta", "pueda"], ["puedas"]),
    ("Do you have bleach?", "en", "", ["cloro"], ["lejía"]), ("I'm tired.", "en", "f", ["cansada"], []), ("I'm tired.", "en", "m", ["cansado"], []),
    ("Where can I park the car? I need an hour.", "en", "", ["estacionar", "carro", "hora"], ["aparcar", "coche"]),
]
CLIPS = {"h42": "scorpion in the shower", "h44": "cards or only cash", "h37": "breathe but her chest hurts", "h39": "I didn't order this"}
SAY = ["¿Me puede hacer un descuento, por favor?", "Hay un alacrán en la regadera.", "Son $1,250 pesos.", "Buenos días. ¿Dónde está el baño?", "La bomba hace mucho ruido y no sale agua caliente."]
plain = lambda s: re.sub(r"[^a-z]", "", "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c)))
CALL = """async ([k, a, l, me]) => { const t = performance.now(); let r; try { r = k === 'mt' ? await oraleOffline.mt(a, l, me)
  : await oraleOffline.stt(new Float32Array(new Int16Array(Uint8Array.from(atob(a), c => c.charCodeAt(0)).buffer)).map(x => x / 32768), l); } catch (e) { r = 'ERROR ' + e.message; } return [Math.round(performance.now() - t), r]; }"""

with sync_playwright() as pw:
    b = getattr(pw, B).launch_persistent_context(str(ROOT / "tests" / f".pack-{B}"), headless=True)
    p = b.new_page()
    p.goto(url); p.wait_for_function("window.oraleOffline && !['checking', 'loading'].includes(oraleOffline.status.state)", timeout=60000)
    # With the service worker in charge, as on the live site: WebKit once stalled there and nowhere else.
    p.evaluate("navigator.serviceWorker.register('sw.js').then(() => navigator.serviceWorker.ready)"); p.wait_for_timeout(1500); p.reload()
    p.wait_for_function("window.oraleOffline && !['checking', 'loading'].includes(oraleOffline.status.state)", timeout=60000)
    if not p.evaluate("oraleOffline.ready()"):
        print("downloading the pack...", flush=True); t = time.time(); p.evaluate("void oraleOffline.download()"); p.wait_for_function("oraleOffline.status.state !== 'loading'", timeout=300000)
        print(f"  took {time.time() - t:.0f} s", flush=True)
    if not p.evaluate("oraleOffline.canSay()"): # a pack from before the voice, or a changed engine
        print(f"adding the voice... {p.evaluate('oraleOffline.status')}", flush=True); p.wait_for_function("oraleOffline.status.state === 'ready'"); p.wait_for_timeout(3000)
        p.evaluate("void oraleOffline.download()"); p.wait_for_function("oraleOffline.status.voice !== 'loading'", timeout=200000)
    check(p.evaluate("oraleOffline.canSay()"), "the voice is here")
    check(p.evaluate("oraleOffline.ready()"), f"the pack is here {p.evaluate('oraleOffline.status')}")
    if B == "chromium": # the service worker: the app itself has to open without signal
        p.evaluate("""async () => { const r = await navigator.serviceWorker.register('sw.js'); await r.update(); const w = r.installing || r.waiting || r.active;
          while (w.state !== 'activated') await new Promise(ok => setTimeout(ok, 100)); }""")
        p.reload(); p.wait_for_function("window.oraleOffline?.ready()")
        if not args:
            hang.set(); t = time.time(); p.reload(); p.wait_for_function("window.oraleOffline?.ready()", timeout=60000); s = time.time() - t; hang.clear()
            check(s < 5, f"a signal that never answers: the app still opens ({s:.1f} s)")
        b.set_offline(True); t = time.time(); p.reload(); p.wait_for_function("window.oraleOffline?.ready()")
        check(time.time() - t < 3 and p.evaluate("typeof matchPhrase") == "function", f"no signal: the app opens from the phone ({time.time() - t:.1f} s)")
        reqs = None
    else: # Playwright's offline switch also blocks WebKit's in-page workers, which being out of signal does not
        reqs = []; b.route(lambda u: u.startswith("http"), lambda r: (reqs.append(r.request.url), r.abort()))
        if not args: srv.shutdown(); srv.server_close()
    for text, frm, me, want, ban in MT:
        ms, got = p.evaluate(CALL, ["mt", text, frm, me]); low = got.lower()
        check(all(any(o in low for o in w.lower().split("|")) for w in want) and not any(x.lower() in low for x in ban), f"{text}{' (' + me + ')' if me else ''} -> {got}  [{ms} ms]")
    for name, want in CLIPS.items():
        w = wave.open(str(ROOT / "tests" / "clips" / f"{name}.wav"))
        ms, got = p.evaluate(CALL, ["stt", base64.b64encode(w.readframes(w.getnframes())).decode(), "en"])
        check(want.lower() in got.lower(), f"heard: {got}  [{w.getnframes() / 16000:.1f} s of sound in {ms} ms]")
    for text in SAY: # the offline ear checks the offline mouth
        ms, sec, got = p.evaluate("""async (t) => { const t0 = performance.now(), w = await oraleOffline.say(oraleSpell(t)), ms = performance.now() - t0, x = new Int16Array(w, 44), n = Math.floor(x.length * 16000 / 22050), a = new Float32Array(n);
          for (let i = 0; i < n; i++) { const at = i * 22050 / 16000, j = Math.floor(at); a[i] = ((x[j] || 0) * (1 - at + j) + (x[j + 1] || 0) * (at - j)) / 32768; }
          return [Math.round(ms), x.length / 22050, await oraleOffline.stt(a, 'es')]; }""", text)
        want, have = plain(p.evaluate("(t) => oraleSpell(t)", text)), plain(got)
        check(difflib.SequenceMatcher(None, want, have).ratio() > .85, f"said {text!r}, heard {got!r}  [{sec:.1f} s of sound in {ms} ms]")
    if reqs is not None: check(not reqs, f"nothing asked for the network {reqs[:3]}")
    b.close()
print("\nALL PASS" if not fails else f"\n{len(fails)} FAILED")
sys.exit(1 if fails else 0)
