# ¡Órale! Mexican Spanish Phrasebook

A mobile phrasebook for the Mexican Spanish you actually use: everyday phrases, ordering at restaurants, and shopping.

**Live:** https://paulrenzi.github.io/mexican-spanish-flashcards/

- **Phrases** (the default) is organized by situation: Everyday, Restaurant, Store, Garden (vivero), Gas station (gasolinera), Pharmacy (farmacia), Doctor & dentist (consultorio), House cleaning (limpieza), Repairs at home (reparaciones), Taxi & colectivo, Police & traffic stop, Bank & money, Buying a house (bienes raíces), picked from the **Situations** button, which shows all 13 at once. Each situation is a list of topic keywords (e.g. *Water requirements*, *Light requirements*) that expand into what you ask, what you'll hear back, and single words.
- 🔊 reads the phrase aloud, recorded ahead of time (`audio/`, 9 MB for each voice, fetched once and kept on the phone). The "I'm a man / woman" setting in Talk picks the voice everywhere; until one is picked it is the woman's. ⤢ shows it full-screen to hand to the staff.
- Search covers every situation at once.
- **Practice** is the old flashcard mode for the current situation: tap to flip, swipe right if you know it.
- **Talk**: tap **English** and speak to get Mexican Spanish, spoken aloud. Tap **Español** to hear what they say back in English. Replay it, slow it down, or show it big.
  - The phrasebook answers only when the words match exactly, question mark and all. Everything else is translated by Claude. (A fuzzy match once turned "sin leche" into "with milk"; `tests/render_check.py` guards it.)
  - Claude gets the last four lines of the conversation (15 minutes at most) and the "I'm a man / woman" setting. **New chat** clears both the screen and that memory.
  - Local place names (Akumal, Yal-Ku, Xel-Há…) are spelled right by `voice/origin/prompt.py`.
  - With no signal, or one too weak to answer in 5 seconds, Talk does the listening and translating on the phone. Tap **Make Talk work without signal** once, on Wi-Fi (545 MB; one voice included; the other is 65 to 78 MB more). On an iPhone do it in the home screen app, because Safari keeps separate storage. Offline lines are labelled, and rougher than Claude's.
  - Backend: `voice/` (see `docs/HANDOFF-VOICE-DICTATION-BUILT-20260929.md`).
- Progress and open topics are saved on your device. Works offline after the first visit.

Plain HTML/CSS/JS, no build step. Phrases live in `phrases.js`; `tu` and `tuPr` hold a polite phrase's casual version, shown under it and offered in Talk. The "Polite or casual?" note (`#tip` in `index.html`) explains when to use which; it opens from the top of Phrases and from "When?" in Talk. A new or changed phrase is spoken by the server until its recording is made (`voice/origin/record_phrases.py`).

Sound: `sound.js` (the player and every speaker button's states), `spell.js` (numbers, prices and times as words). Why it does not use the phone's built-in voice: `docs/OFFLINE-20261231.md`.

The offline half: `offline.js` (page side), `offline/engine.js` (built from `offline/src` with `npm install && npm run build`; commit the output). Why it is built this way: `docs/OFFLINE-20261231.md`.

Test: `python tests/offline_check.py` (no signal, weak signal, crashes; models faked), `python tests/offline_engine_check.py webkit` and `chromium` (the real models, network cut), `python tests/iphone_check.py` (a phone that only makes sound from a tap, every speaker button, and the top-of-screen blur, imitated), `python tests/spares_check.py`, `python tests/render_check.py` (Playwright, iPhone and 360px viewports; add `phrases` or `talk` to run half) and `python tests/prompt_check.py`.

Font: Gabarito, SIL Open Font License (`fonts/OFL.txt`).

Offline models: [Canary 180M Flash](https://huggingface.co/nvidia/canary-180m-flash) by NVIDIA, CC BY 4.0, converted to ONNX by [istupakov](https://huggingface.co/istupakov/canary-180m-flash-onnx) (its weights are used unchanged, through a small stub). Translation: [opus-mt](https://github.com/Helsinki-NLP/Opus-MT) en-es and es-en by the University of Helsinki, ONNX by Xenova. Run by onnxruntime-web (MIT) and transformers.js (Apache 2.0); `offline/mel.onnx` is from onnx-asr (MIT).

Voice: [Piper](https://github.com/OHF-voice/piper1-gpl) (GPL-3.0, on the server) with two voices. Woman: [es_MX "claude", high](https://huggingface.co/rhasspy/piper-voices/tree/main/es/es_MX/claude/high) (Apache 2.0). Man: [es_ES "sharvard", speaker M](https://huggingface.co/rhasspy/piper-voices/tree/main/es/es_ES/sharvard/medium), trained on the [Sharvard Corpus](https://datashare.ed.ac.uk/handle/10283/574) (CC BY 3.0), used unchanged but with Latin American pronunciation. On the phone, spelling is turned into sounds by [piper-wasm](https://github.com/diffusionstudio/piper-wasm) (MIT), which contains [eSpeak NG](https://github.com/espeak-ng/espeak-ng) (GPL-3.0; source at that link); `offline/sounds.bin` is its Spanish part. The server keeps both in `~/.local/share/mx-voice/` (sha256 `3ef40a71…083ea0` and `234dc4cf…8c528a54`, each with its `.onnx.json`).
