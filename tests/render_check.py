"""Render the site on an iPhone-sized viewport and drive it. Usage: python tests/render_check.py [phrases|talk] [url]
The two halves are independent and can run side by side; with neither named, both run."""
import sys, subprocess, time, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "shots"
OUT.mkdir(exist_ok=True)

sys.stdout.reconfigure(encoding="utf-8")
args = sys.argv[1:]
part = args.pop(0) if args and args[0] in ("phrases", "talk") else None
PORT = "8767" if part == "talk" else "8765"
url = args[0] if args else None
server = None
if not url:
    server = subprocess.Popen([sys.executable, "-m", "http.server", PORT], cwd=ROOT,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1)
    url = f"http://localhost:{PORT}/"

fails = []
def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)

try:
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        if part != "talk":
            ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                is_mobile=True, has_touch=True)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url + ("&" if "?" in url else "?") + "cb=" + str(time.time()))
            page.wait_for_selector(".topic")
            page.evaluate("localStorage.clear()")
            page.reload()

            def situation(p, cid):
                p.click("#catBtn")
                p.click(f".cat[data-cat={cid}]")
            page.click("#catBtn")
            cats = page.locator(".cat").count()
            check(cats == 13, f"13 situations in the picker (got {cats})")
            seen_all = page.evaluate("[...document.querySelectorAll('.cat')].every(c => { const r = c.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight && c.scrollWidth <= c.clientWidth; })")
            check(seen_all, "every situation is on screen at once with its whole name")
            check(page.get_attribute(".cat[data-cat=garden]", "aria-current") == "true", "garden is the default")
            page.screenshot(path=str(OUT / "4-situations.png"))
            page.click("#catsClose")
            check(not page.is_visible("#cats"), "the picker closes")
            check(page.is_visible("#listView") and not page.is_visible("#cardsView"), "opens on Phrases, not flashcards")
            check(page.evaluate("document.fonts.ready.then(() => document.fonts.check('700 16px Gabarito') && [...document.fonts].some(f => f.status === 'loaded'))"), "the app's own font loads")
            low = page.evaluate("""() => { const lum = (c) => { const v = c.map(x => { x /= 255; return x <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4; }); return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; };
              return [...document.querySelectorAll('.cat'), ...document.querySelectorAll('.mic')].map(e => [e.dataset.cat || e.dataset.from, 1.05 / (lum(getComputedStyle(e).backgroundColor.match(/[0-9.]+/g).slice(0, 3).map(Number)) + .05)]).filter(x => x[1] < 4.5); }""")
            check(low == [], f"white text is readable (4.5:1) on every wall {low}")
            opened = page.locator(".topic[open]").count()
            check(opened == 2, f"water + light open by default (got {opened})")
            check(page.locator(".topic[data-topic=water][open] .l-es").first.inner_text() == "¿Cada cuánto se riega?", "water topic expands into phrases")
            page.screenshot(path=str(OUT / "1-garden.png"), full_page=True)
            page.click(".topic[data-topic=soil] summary")
            check(page.locator(".topic[data-topic=soil]").get_attribute("open") is not None, "tapping a keyword expands it")
            check(page.locator(".topic[data-topic=soil] .word").count() >= 5, "soil topic has word chips")
            page.wait_for_timeout(150)  # the browser reports the opened topic a moment after the tap
            page.reload()
            check(page.locator(".topic[data-topic=soil]").get_attribute("open") is not None, "open topics persist")
            page.click(".topic[data-topic=water] [data-show]")
            check(page.is_visible("#show") and page.inner_text("#showEs") == "¿Cada cuánto se riega?", "show-big overlay")
            page.screenshot(path=str(OUT / "2-show.png"))
            page.click("#show")
            check(not page.is_visible("#show"), "tap closes overlay")

            page.fill("#search", "cuenta")
            n = page.locator("#list .item").count()
            check(n >= 1, f"search 'cuenta' finds restaurant rows from the garden tab (got {n})")
            page.fill("#search", "")

            # Polite and casual side by side
            page.fill("#search", "y tu")
            hit = page.locator("#list .item", has=page.locator(".l-es", has_text="¿Y usted?")).filter(has=page.locator(".casual .l-es", has_text="¿Y tú?"))
            check(hit.count() >= 2, f"searching 'y tu' finds ¿Y usted? with ¿Y tú? beside it (got {hit.count()})")
            page.fill("#search", "")
            situation(page, "daily")
            page.click(".topic[data-topic=greet] summary")
            pair = page.locator(".topic[data-topic=greet] .item", has=page.locator(".casual")).first
            check(pair.locator(".l-how").all_inner_texts() == ["Polite", "Casual"] and pair.locator(".l-es").all_inner_texts() == ["¿Cómo está?", "¿Cómo estás?"], "a greeting shows its polite and casual versions, labelled")
            pair.locator(".casual [data-show]").click()
            check(page.inner_text("#showEs") == "¿Cómo estás?" and page.inner_text("#showEn") == "How are you?", "the casual version has its own big view")
            page.click("#show .show-hint")
            half = page.evaluate("PHRASES.filter(p => !p.tu !== !p.tuPr).length")
            check(half == 0 and page.evaluate("PHRASES.filter(p => p.tu).length") >= 25, "every casual version comes with how to say it")
            page.screenshot(path=str(OUT / "14-casual.png"), full_page=True)

            # The note on when to use which
            page.click("#tipBtn")
            check(page.is_visible("#tip") and "Not sure? Use usted." in page.inner_text("#tip"), "the polite-or-casual note opens from Phrases")
            page.evaluate("Promise.all(document.getElementById('tip').getAnimations().map(a => a.finished))")
            fit = page.evaluate("(() => { const t = document.getElementById('tip'), r = t.getBoundingClientRect(); return [t.scrollHeight - t.clientHeight, t.scrollWidth - t.clientWidth, Math.round(r.top), Math.round(r.bottom)]; })()")
            check(fit[0] <= 0 and fit[1] <= 0 and fit[2] >= 0 and fit[3] <= 844, f"the whole note fits without scrolling {fit}")
            for want in ("¿Cómo está?", "¿Cómo estás?"):
                page.click(f"#tip [data-say='{want}']")
                page.wait_for_selector(f"#tip [data-say='{want}'].playing", timeout=8000)
            check(True, "both examples in the note can be heard")
            page.screenshot(path=str(OUT / "16-polite-or-casual.png"))
            page.click("#tipX")
            check(not page.is_visible("#tip"), "the note closes")
            page.fill("#search", "agua"); check(not page.is_visible("#tipBtn"), "the note's strip makes way for search results"); page.fill("#search", "")

            situation(page, "gas")
            check(page.is_visible("#tipBtn"), "the strip is there in every situation")
            check(page.locator(".topic").count() == 7, "gas station has 7 topics")
            check(page.inner_text("#heroName") == "Gas station", "header names the gas station")
            page.click(".topic[data-topic=fill] summary")
            check(page.locator(".topic[data-topic=fill] .item.hear").count() >= 5, "gas fill-up has things you'll hear")
            page.screenshot(path=str(OUT / "3-gas.png"), full_page=True)
            page.click(".topic[data-topic=fill] summary")
            situation(page, "pharmacy")
            check(page.locator(".topic").count() == 7, "pharmacy has 7 topics")
            check(page.inner_text("#heroName") == "Pharmacy", "header names the pharmacy")
            check(page.locator(".topic[data-topic=dose] .item.hear").count() >= 5, "pharmacy dosing has things you'll hear")
            page.screenshot(path=str(OUT / "7-pharmacy.png"), full_page=True)
            situation(page, "clean")
            check(page.locator(".topic").count() == 7, "house cleaning has 7 topics")
            check(page.inner_text("#heroName") == "House cleaning", "header names house cleaning")
            check(page.locator(".topic[data-topic=supplies] .word").count() >= 10, "cleaning supplies has word chips")
            page.screenshot(path=str(OUT / "8-clean.png"), full_page=True)
            for cid, name, ntop in [("doctor", "Doctor & dentist", 9), ("repair", "Repairs at home", 7), ("taxi", "Taxi & colectivo", 6), ("police", "Police & traffic stop", 6),
                                    ("bank", "Bank & money", 7), ("house", "Buying a house", 7)]:
                situation(page, cid)
                check(page.locator(".topic").count() == ntop, f"{cid} has {ntop} topics")
                check(page.inner_text("#heroName") == name, f"header names {name}")
                check(page.locator(".topic .item, .topic .word").count() >= 50, f"{cid} has 50+ phrases")
                if cid == "doctor":
                    page.screenshot(path=str(OUT / "10-doctor.png"), full_page=True)
                    check(page.locator(".topic[data-topic=dentist] .item").count() >= 10, "doctor has dentist phrases")
            page.screenshot(path=str(OUT / "9-house.png"), full_page=True)
            check(page.locator(".topic[data-topic=finish] .item").count() >= 10, "house has finishing-the-house phrases")
            situation(page, "food")
            check(page.locator(".topic").count() == 6, "restaurant has 6 topics")
            page.click(".mode[data-mode=cards]")
            check(page.inner_text("#frontText") == "A table for two, please", "practice deck follows the tab")
            page.click("#card"); page.wait_for_timeout(600)
            check("flipped" in page.get_attribute("#card", "class"), "tap flips the card")
            page.click("#gotBtn")
            check(page.inner_text("#progressText").startswith("1 of"), "Got it counts learned")
            page.click("#dirBtn")
            check(page.inner_text("#frontText") != "", "direction toggle works")
            page.click(".mode[data-mode=list]")

            # overflow: every card's back must fit without horizontal scroll
            overflow = page.evaluate("document.documentElement.scrollWidth > innerWidth")
            check(not overflow, "no horizontal overflow")
            page.set_viewport_size({"width": 360, "height": 740})
            situation(page, "garden")
            page.click("#toggleAll")
            overflow = page.evaluate("document.documentElement.scrollWidth > innerWidth")
            check(not overflow, "no horizontal overflow at 360px with every topic open")
            page.screenshot(path=str(OUT / "5-narrow.png"))
            nav_ok = page.evaluate("(() => { const r = document.querySelector('.modes').getBoundingClientRect(); return Math.round(r.bottom) === innerHeight; })()")
            check(nav_ok, "tab bar is pinned to the bottom")
            check(not errors, f"no JS errors {errors}")
            dark = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                                 has_touch=True, color_scheme="dark")
            dp = dark.new_page()
            dp.goto(url + ("&" if "?" in url else "?") + "cb=" + str(time.time()))
            dp.wait_for_selector(".topic")
            bg = dp.evaluate("getComputedStyle(document.body).backgroundColor")
            check(bg == "rgb(19, 16, 23)", f"dark mode follows the phone (bg {bg})")
            dp.screenshot(path=str(OUT / "6-dark.png"))

        if part != "phrases":
            # Talk: the Worker is mocked here; the fake Chromium mic records a tone, the page posts the recording as-is.
            tc = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                               has_touch=True, permissions=["microphone"])
            tp = tc.new_page()
            terr = []
            tp.on("pageerror", lambda e: terr.append(str(e)))
            seen = {"stt": [], "translate": [], "tts": [], "played": []}
            stt_reply = {"body": ""}
            def on_stt(route):
                body = route.request.post_data_buffer or b""
                seen["stt"].append((route.request.url, body[:4], len(body)))
                route.fulfill(status=stt_reply.get("status", 200), content_type="application/json", body=stt_reply["body"])
            def on_translate(route):
                seen["translate"].append(route.request.post_data_json)
                route.fulfill(status=200, content_type="application/json", body='{"text": "¿Me puede hacer un descuento, por favor?", "ms": 2900}')
            tp.route("https://mx-voice.paulmichaelrenzi.workers.dev/stt*", on_stt)
            tp.route("https://mx-voice.paulmichaelrenzi.workers.dev/translate", on_translate)
            def on_tts(route):
                seen["tts"].append(route.request.post_data_json["text"]); route.fulfill(status=200, content_type="audio/mpeg", body=(ROOT / "tests" / "hola.mp3").read_bytes())
            def on_played(route):
                seen["played"].append(route.request.post_data_json); route.fulfill(status=200, content_type="application/json", body="{}")
            tp.route("https://mx-voice.paulmichaelrenzi.workers.dev/tts", on_tts)
            tp.route("https://mx-voice.paulmichaelrenzi.workers.dev/played", on_played)
            tp.goto(url + ("&" if "?" in url else "?") + "cb=" + str(time.time()))
            tp.wait_for_selector(".topic")
            tp.click(".mode[data-mode=talk]")
            check(tp.is_visible("#talkView") and not tp.is_visible("#listView"), "Talk tab opens the talk view")
            check(not tp.is_visible("#hero"), "talk view hides the situation header")
            sizes = tp.evaluate("[...document.querySelectorAll('.mic')].map(m => m.offsetHeight)")
            check(min(sizes) > 250, f"before a conversation the two mics fill the screen ({sizes})")
            tp.screenshot(path=str(OUT / "10-talk-start.png"))
            # The phrasebook answers word for word or not at all. Every line in WRONG once got a confident wrong answer.
            WRONG = [("Un café sin leche, por favor", "es"), ("Un café sin leche", "es"), ("No coma nada en doce horas.", "es"), ("No coma nada en tres horas.", "es"),
                     ("Pase a la ventanilla seis.", "es"), ("Una mesa para tres, por favor", "es"), ("Una mesa para tres", "es"), ("Está lejos.", "es"),
                     ("She can breathe.", "en"), ("It is spicy", "en"), ("Can you give me a discount please", "en"),
                     ("tengo un piquete que se ve infectada", "es"), ("I'm lost", "en"), ("I'm diabetic.", "en"), ("perdida", "es"),
                     ("¿Cómo se llama?", "es"), ("¿De dónde es?", "es"), ("Y tú", "es")]  # the first two can be about a third person
            got = tp.evaluate("w => w.map(([t, l]) => matchPhrase(t, l)?.other ?? null)", WRONG)
            for (t, l), g in zip(WRONG, got):
                check(g is None, f"{t!r} is left to Claude (phrasebook said {g!r})")
            RIGHT = [("Is there an ATM around here?", "en", "¿Hay un cajero por aquí?"), ("¿Hay un cajero por aquí?", "es", "Is there an ATM around here?"),
                     ("tengo un piquete que se ve infectado", "es", "I have a bite that looks infected."), ("¿Está lejos?", "es", "Is it far?"),
                     ("And you?", "en", "¿Y usted?"), ("¿Y tú?", "es", "And you?"), ("¿Cómo estás?", "es", "How are you?"), ("How are you?", "en", "¿Cómo está?")]
            for t, l, want in RIGHT:
                g = tp.evaluate("([t, l]) => matchPhrase(t, l)?.other ?? null", [t, l])
                check(g == want, f"{t!r} comes from the phrasebook ({g!r})")
            g = tp.evaluate("matchPhrase('cloro', 'es')?.other ?? ''")
            check("bleach" in g, f"a single word matches with or without its article ({g!r})")
            # Drop, or swap, any one word of any sentence, and flip every question to a statement: nothing may still match,
            # unless the changed line is itself, word for word, another phrase in the book.
            bad = tp.evaluate("""() => { const out = []; let n = 0; const key = s => (/[¿?]/.test(s) ? '?' : '') + s.toLowerCase().replace(/[^\\p{L}\\p{N} ]/gu, '').trim();
              for (const l of ['es', 'en']) { const all = l === 'en' ? PHRASES : PHRASES.flatMap(p => p.tu ? [p, { ...p, es: p.tu }] : [p]), book = new Set(all.map(p => key(p[l])));
                for (const p of all) { if (p.kind === 'word' || / \\/ |…|\\(/.test(p.es + p.en)) continue;
                  const w = p[l].split(' '), tries = [];
                  w.forEach((x, i) => { tries.push([...w.slice(0, i), ...w.slice(i + 1)].join(' ')); tries.push([...w.slice(0, i), 'zorro', ...w.slice(i + 1)].join(' ')); });
                  if (/[?]/.test(p[l])) tries.push(p[l].replace(/[¿?]/g, '') + '.');
                  for (const t of tries) { if (!key(t) || book.has(key(t))) continue; n++; const m = matchPhrase(t, l); if (m && m.p.kind !== 'word') out.push([t, m.other]); } } }
              return [n, out.length, out.slice(0, 8)]; }""")
            check(bad[0] > 5000 and bad[1] == 0, f"{bad[0]} one-word changes and flipped questions, {bad[1]} still answered from the phrasebook {bad[2]}")

            stt_reply["body"] = '{"text": "Tengo un piquete que se ve infectado."}'
            tp.click(".mic[data-from=es]")
            tp.wait_for_selector(".mic.rec")
            check(tp.inner_text(".mic.rec .m-hint") == "Toque para terminar", "the Spanish mic says, in Spanish, how to stop")
            tp.wait_for_timeout(1500)
            tp.click(".mic[data-from=es]")
            tp.wait_for_selector(".turn .t-out")
            check(bool(seen["stt"]) and "lang=es" in seen["stt"][0][0] and seen["stt"][0][1] == bytes.fromhex("1a45dfa3") and seen["stt"][0][2] > 1000,
                  f"recording is posted to /stt as the browser's own webm ({seen['stt'][:1] and seen['stt'][0][1:]})")
            check(tp.inner_text(".turn .t-out") == "I have a bite that looks infected.", "Spanish speech is answered from the phrasebook")
            check(tp.inner_text(".turn .t-src") == "From the phrasebook" and not seen["translate"], "phrasebook match skips the model")

            stt_reply["body"] = '{"text": "Can you give me a discount, please?"}'
            tp.click(".mic[data-from=en]"); tp.wait_for_timeout(1200); tp.click(".mic[data-from=en]")
            tp.wait_for_function("document.querySelectorAll('.turn .t-out').length === 2")
            first = tp.locator(".turn").last
            check(seen["translate"] == [{"text": "Can you give me a discount, please?", "from": "en", "me": "",
                                         "ctx": [{"from": "es", "text": "Tengo un piquete que se ve infectado.", "out": "I have a bite that looks infected."}]}],
                  f"unmatched English goes to /translate with the line before it ({seen['translate']})")
            check(first.locator(".t-out").inner_text() == "¿Me puede hacer un descuento, por favor?" and first.locator(".t-heard").inner_text() == "Can you give me a discount, please?",
                  "newest turn is at the bottom, translation big with what was said above it")
            docked = tp.evaluate("[...document.querySelectorAll('.mic')].map(m => m.offsetHeight)")
            check(max(docked) < 130, f"once there is a conversation the mics shrink under it ({docked})")
            tp.evaluate("(() => { const u = [], play = HTMLMediaElement.prototype.play; window.__said = u; HTMLMediaElement.prototype.play = function () { u.push(Math.round(this.playbackRate * 100)); return play.call(this); }; oraleHush(); })()")
            first.locator(".t-slow").click(); tp.wait_for_timeout(200); first.locator(".t-say").click(); tp.wait_for_timeout(200)
            check(tp.evaluate("__said") == [70, 100] and set(seen["tts"]) == {"¿Me puede hacer un descuento, por favor?"}, f"replay and slow replay both speak the Spanish ({tp.evaluate('__said')}, {seen['tts']})")
            for _ in range(30):
                if seen["played"]: break
                tp.wait_for_timeout(100)
            check(seen["played"] and seen["played"][0]["ok"] and len(seen["played"]) == 1, f"a real MP3 really played, start to finish, with no error ({seen['played']})")
            tp.wait_for_function("!document.querySelector('.playing')")
            tp.evaluate("(() => { window.__play = HTMLMediaElement.prototype.play; HTMLMediaElement.prototype.play = () => Promise.reject(new DOMException('x', 'NotSupportedError')); const n = AudioBufferSourceNode.prototype, s = n.start; window.__second = 0; n.start = function () { __second = this.buffer.duration; return s.call(this); }; })()")
            first.locator(".t-say").click(); tp.wait_for_timeout(900)
            check(tp.evaluate("__second") > 2 and first.locator(".t-say.playing").count() == 1 and not tp.is_visible("#toast"), f"an audio element that refuses the sound: it plays another way ({tp.evaluate('__second'):.1f} s)")
            tp.wait_for_function("!document.querySelector('.playing')", timeout=5000); check(True, "and the button goes back when it ends")
            tp.evaluate("void (HTMLMediaElement.prototype.play = __play)")
            first.locator(".t-big").click()
            check(tp.is_visible("#show") and tp.inner_text("#showEs") == "¿Me puede hacer un descuento, por favor?", "a Talk line can be shown big")
            tp.screenshot(path=str(OUT / "13-talk-big.png"))
            tp.click("#show")
            tp.click("[data-me=f]")
            tp.fill("#talkText", "cloro"); tp.click("[data-type-from=es]")
            tp.wait_for_function("document.querySelectorAll('.turn .t-out').length === 3")
            last = seen["translate"][-1]
            check(last["text"] == "cloro" and last["me"] == "f" and len(last["ctx"]) == 2, f"mid-conversation a lone word goes to Claude with its context and the woman setting ({last})")
            for i in range(3):
                tp.fill("#talkText", f"Something new number {i}"); tp.click("[data-type-from=en]")
                tp.wait_for_function(f"document.querySelectorAll('.turn .t-out').length === {4 + i}")
            check(len(seen["translate"][-1]["ctx"]) == 4, "at most four earlier lines are sent")
            vis = tp.evaluate("(() => { const t = document.querySelector('.turn:last-child').getBoundingClientRect(), m = document.querySelector('.mics').getBoundingClientRect(); return t.bottom <= m.top + 1 && t.bottom > m.top - 40; })()")
            check(vis, "a long conversation stays scrolled to the newest line, just above the mics")
            tp.screenshot(path=str(OUT / "11-talk.png"))
            tp.click("#talkClear")
            check(tp.locator(".turn").count() == 0, "New chat clears the conversation")
            tp.fill("#talkText", "One more new thing"); tp.click("[data-type-from=en]")
            tp.wait_for_function("document.querySelectorAll('.turn .t-out').length === 1")
            check(seen["translate"][-1]["ctx"] == [], "New chat also clears what Claude is told")
            tp.reload(); tp.click(".mode[data-mode=talk]")
            check(tp.get_attribute("[data-me=f]", "aria-pressed") == "true", "the man/woman setting is remembered")
            tp.fill("#talkText", "Can you give me a discount, please?"); tp.click("[data-type-from=en]"); tp.wait_for_selector(".turn .t-out")
            check(tp.inner_text(".turn .t-src") == "Translated by Claude", "model translations are labelled")

            stt_reply.update(status=503, body='{"error": "origin_not_connected"}')
            tp.click(".mic[data-from=en]"); tp.wait_for_timeout(800); tp.click(".mic[data-from=en]")
            tp.wait_for_selector(".turn.err")
            check("isn't connected yet" in tp.inner_text(".turn.err .t-err"), "an unconnected voice server says so plainly")
            tp.fill("#talkText", "¿Hay un cajero por aquí?")
            tp.click("[data-type-from=es]")
            tp.wait_for_function("document.querySelectorAll('.turn').length === 3")
            check(tp.locator(".turn").last.locator(".t-out").inner_text() == "Is there an ATM around here?", "typed Spanish works through the phrasebook")
            check(not tp.evaluate("document.documentElement.scrollWidth > innerWidth"), "talk view has no horizontal overflow")
            tp.fill("#talkText", "How are you?"); tp.click("[data-type-from=en]")
            tp.wait_for_selector(".t-tu")
            turn = tp.locator(".turn").last
            check(turn.locator(".t-out").inner_text() == "¿Cómo está?" and turn.locator(".t-tu span").inner_text().strip() == "Casual: ¿Cómo estás?", "Talk gives the polite version big and the casual one under it")
            turn.locator(".t-when").click()
            check(tp.is_visible("#tip"), "When? opens the polite-or-casual note in Talk"); tp.click("#tipX")
            turn.locator(".t-tu [data-say]").click()
            tp.wait_for_selector(".t-tu [data-say].playing", timeout=5000); check(True, "and the casual one has its own speaker")
            tp.screenshot(path=str(OUT / "15-talk-casual.png"))
            tp.set_viewport_size({"width": 360, "height": 740})
            hdr = tp.evaluate("(() => { const r = document.querySelector('.modes').getBoundingClientRect(); return [innerWidth, Math.round(r.right), document.documentElement.scrollWidth]; })()")
            check(hdr[0] == 360 and hdr[1] <= 360 and hdr[2] <= 360, f"three tabs fit at 360px without the page zooming out (innerWidth, tabs right, scrollWidth = {hdr})")
            tp.screenshot(path=str(OUT / "12-talk-narrow.png"))
            check(not terr, f"no JS errors in talk {terr}")
        b.close()
finally:
    if server:
        server.terminate()

print("\nALL PASS" if not fails else f"\n{len(fails)} FAILED")
sys.exit(1 if fails else 0)
