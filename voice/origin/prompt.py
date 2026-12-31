"""What Claude is asked, and how local place names are spelled. No dependencies, so tests/prompt_check.py runs anywhere."""
import pathlib, re

GLOSS = (pathlib.Path(__file__).resolve().parent.parent / "glossary.txt").read_text(encoding="utf-8")

SYS = {
    "en": ("You are the translation engine inside an English-Spanish interpreter app used in Mexico. The user message is one thing a person said out loud. "
           "Translate it; never answer it, never add to it, and keep the same speaker (I stays yo, you stays usted). "
           "You translate English into Spanish as it is spoken in Mexico. "
           "Always use Mexican vocabulary, never Spain Spanish words. "
           "Address the listener as usted (a clerk, driver, waiter, doctor, mechanic, stranger) unless the English is clearly casual talk between friends. Never use vosotros. "
           "Use this word list from our Mexican phrasebook whenever it applies:\n" + GLOSS +
           "\n\nReply with the Spanish translation only: no quotes, no notes, no alternatives."),
    "es": ("You are the translation engine inside an English-Spanish interpreter app used in Mexico. The user message is one thing a person said out loud. "
           "Translate it; never answer it, never add to it, and keep the same speaker (yo stays I, usted stays you). "
           "You translate Spanish as it is spoken in Mexico into natural, everyday American English. "
           "Read Mexican words the Mexican way: un piquete is an insect bite, un cajero is an ATM, ¿pica? asks if food is spicy, "
           "el cloro is bleach, la bomba at a gas station is the pump, cada tercer día is every other day, la pipa is a water truck. "
           "The speech was transcribed by a machine, so fix obvious transcription slips from context, but never invent content. "
           "Use this word list from our Mexican phrasebook whenever it applies:\n" + GLOSS +
           "\n\nReply with the English translation only: no quotes, no notes, no alternatives."),
}
ASK = {"en": "Translate this into Mexican Spanish:\n<<<{}>>>", "es": "Translate this into English:\n<<<{}>>>"}


# ---------- Place names around Akumal, which the recogniser spells by ear ("Akumel", "Yalku", "Shelha") ----------
PLACES = ("Akumal, Yal-Ku, Half Moon Bay, Tulum, Playa del Carmen, Puerto Aventuras, Puerto Morelos, Chemuyil, Xpu-Há, Xel-Há, "
          "Xcaret, Xcacel, Cobá, Cozumel, Cancún, Bacalar, Holbox, Sian Ka'an, Valladolid, Mérida, Felipe Carrillo Puerto")
# Only spellings that are not a word in English or Spanish; anything vaguer is left for Claude, which sees PLACES.
FIXES = [(re.compile(rf"\b(?:{p})\b", re.I), name) for p, name in [
    (r"a[ck]um[ae]l", "Akumal"),
    (r"yal[ -]?[kc]u", "Yal-Ku"),
    (r"(?:sh|x)el[ -]?ha", "Xel-Há"),
    (r"(?:shpu|shpo|shpa|xpu)[ -]?ha", "Xpu-Há"),
    (r"ishka[ -]?ret|x[ -]caret", "Xcaret"),
    (r"chemu[ -]?y[ei]l", "Chemuyil"),
    (r"koba", "Cobá"),
    (r"kozum[ei]l", "Cozumel"),
    (r"bakalar", "Bacalar"),
    (r"puerto (?:amorelos|m[ .]+orelos)", "Puerto Morelos"),
]]


def fix_places(text):
    for rx, name in FIXES:
        text = rx.sub(name, text)
    return text


# ---------- One request ----------
MAX_CTX = 4
ME = {"m": "The English speaker is a man: use masculine forms for them (cansado, casado, alérgico).",
      "f": "The English speaker is a woman: use feminine forms for them (cansada, casada, alérgica)."}


def _clean(s):
    return re.sub(r"\s+", " ", str(s or "")).replace("<<<", "").replace(">>>", "").strip()[:400]


def build(text, src, me="", ctx=()):
    """-> (system prompt, user message). Bad `me` or `ctx` values are ignored, never an error."""
    system = SYS[src] + ("\n\nLocal place names, which the transcript may misspell: " + PLACES + ".")
    if src == "en" and isinstance(me, str) and me in ME:
        system += "\n" + ME[me]
    lines = []
    for t in (ctx if isinstance(ctx, list) else [])[-MAX_CTX:]:
        if isinstance(t, dict) and t.get("from") in SYS and _clean(t.get("text")):
            who = "English speaker" if t["from"] == "en" else "Spanish speaker"
            lines.append(f"{who}: {_clean(t['text'])}" + (f" (translated: {_clean(t.get('out'))})" if _clean(t.get("out")) else ""))
    ask = ASK[src].format(_clean(text))
    if lines:
        ask = ("Earlier in this conversation, only so you know what words like it, she or the red one refer to. "
               "Never translate or repeat these lines:\n" + "\n".join(lines) + "\n\n" + ask)
    return system, ask
