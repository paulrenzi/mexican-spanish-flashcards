"""Place-name spelling and the request sent to Claude. No network, no model. Usage: python tests/prompt_check.py"""
import pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "voice" / "origin"))
sys.stdout.reconfigure(encoding="utf-8")
from prompt import build, fix_places

fails = 0
def check(cond, msg):
    global fails
    print(("PASS " if cond else "FAIL ") + msg)
    fails += not cond

# What the live recogniser really wrote for these places on 2026-12-31, plus two from the day before.
for heard, want in [
    ("How far is it to Akumel?", "How far is it to Akumal?"), ("Acumal", "Akumal"),
    ("Is the Yalku Lagoon open today?", "Is the Yal-Ku Lagoon open today?"),
    ("We want to go to Shelha tomorrow.", "We want to go to Xel-Há tomorrow."),
    ("Can you take us to Shpoha Beach?", "Can you take us to Xpu-Há Beach?"), ("Shpaha Beach", "Xpu-Há Beach"),
    ("Does this van stop at Ishka RET?", "Does this van stop at Xcaret?"),
    ("The mechanic is in Chemu Yel", "The mechanic is in Chemuyil"), ("ChemuyEL", "Chemuyil"),
    ("How long is the drive to Koba?", "How long is the drive to Cobá?"),
    ("the last ferry to Kozumil?", "the last ferry to Cozumel?"), ("Is Bakalar worth visiting?", "Is Bacalar worth visiting?"),
    ("a bus to Puerto Amorelos?", "a bus to Puerto Morelos?"), ("a bus to Puerto M Orelos?", "a bus to Puerto Morelos?"),
]:
    got = fix_places(heard)
    check(got == want, f"{heard!r} -> {got!r}")
for same in ["¿A qué hora sale?", "Voy a Tulum y a Playa del Carmen.", "Akumal", "Yal-Ku", "Xel-Há", "She'll have the shell.", "Me duele el oído."]:
    check(fix_places(same) == same, f"left alone: {same!r}")

s, a = build("I'm tired", "en")
check("is a man" not in s and "is a woman" not in s and "Earlier" not in a, "no setting and no history: neither is mentioned")
check("speaker is a woman" in build("I'm tired", "en", "f")[0], "woman setting reaches the prompt")
check("speaker is a man" in build("I'm tired", "en", "m")[0], "man setting reaches the prompt")
check("is a woman" not in build("Estoy cansado", "es", "f")[0], "the setting is only about the English speaker")
ctx = [{"from": "en", "text": f"line {i}", "out": f"linea {i}"} for i in range(6)]
_, a = build("El rojo", "es", "", ctx)
check("line 5" in a and "line 2" in a and "line 1" not in a, "only the last four lines are sent")
check(a.rstrip().endswith("<<<El rojo>>>"), "the line to translate comes last")
for bad in [None, "x", 5, {}, [None, 3, {"from": "fr", "text": "x"}, {"from": "en"}]]:
    check("Earlier" not in build("hola", "es", bad, bad)[1], f"bad history ignored: {bad!r}")
check(build("hi", "en", {}, None)[1].endswith("<<<hi>>>"), "a malformed setting is ignored for English too")
check("a>>> b" not in build("a>>> b", "en")[1], "a line cannot close the fence")

print("\nALL PASS" if not fails else f"\n{fails} FAILED")
sys.exit(bool(fails))
