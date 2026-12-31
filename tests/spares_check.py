"""The waiting-process pool in voice/origin/claude_line.py, with a fake claude. No network. python tests/spares_check.py"""
import io, json, pathlib, sys, time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "voice/origin"))
import claude_line as c

fails = 0
def check(name, ok):
    global fails
    fails += not ok
    print("PASS" if ok else "FAIL", name)

class Fake:
    made = []
    def __init__(self, system, broken=False):
        self.system, self.dead, self.got = system, False, []
        self.stdin, self.stdout = io.StringIO(), io.StringIO("" if broken else json.dumps({"type": "system"}) + "\n" + json.dumps({"type": "result", "result": f"answer {system}"}) + "\n")
        Fake.made.append(self)
    def poll(self): return 0 if self.dead else None
    def kill(self): self.dead = True
    def wait(self): return 0

def settle(s, n):
    for _ in range(100):
        if len(s.waiting) == n and all(p.poll() is None for p, _ in s.waiting.values()): return True
        time.sleep(0.01)
    return False

now = [1000.0]
s = c.Spares(spawn=Fake, clock=lambda: now[0])
check("the first line works with nothing waiting", s.answer("A", "hi") == ("answer A", False))
check("a spare is waiting after it", settle(s, 1))
spare = s.waiting["A"][0]
check("the next line uses the spare", s.answer("A", "hi") == ("answer A", True))
check("a spare is used once, then ended", spare.dead and settle(s, 1) and s.waiting["A"][0] is not spare)
check("another setting never gets this one's spare", s.answer("B", "hi") == ("answer B", False) and settle(s, 2))

s.waiting["A"][0].dead = True
check("a spare that died is not used", s.answer("A", "hi") == ("answer A", False))
settle(s, 2)
now[0] += c.MAX_AGE + 1
check("a spare past its age is not used", s.answer("A", "hi") == ("answer A", False))
settle(s, 2)

c.end(s.waiting["A"][0])
broken = Fake("A", broken=True)
s.waiting["A"] = (broken, now[0])
check("a spare that gives no answer is retried from scratch", s.answer("A", "hi") == ("answer A", False) and broken.dead)
settle(s, 2)

for x in "CDE": s.put(x)
check("never more than MAX_SPARES waiting", len(s.waiting) == c.MAX_SPARES and list(s.waiting) == ["C", "D", "E"])
check("the ones that gave up their place were ended", sum(not p.dead for p in Fake.made) == c.MAX_SPARES)
now[0] += c.MAX_AGE * 0.9
old = [p for p, _ in s.waiting.values()]
s.refresh()
check("refresh replaces aging spares", all(p.dead for p in old) and len(s.waiting) == c.MAX_SPARES)
check("no paid-API variable and no secret reaches claude", not [k for k in c.ENV if k.startswith("ANTHROPIC_") or k == "ORIGIN_SECRET"])
print("ALL PASS" if not fails else f"{fails} FAILED")
sys.exit(bool(fails))
