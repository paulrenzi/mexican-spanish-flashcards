"""One translation = one `claude -p` on the Max plan login, never the paid API (every ANTHROPIC_* variable is stripped).

Measured on claude-dev 2026-12-31, median per line: `opus` as it was 1.46 s and 1.94 s of CPU; Sonnet 5.6 with the
extras off 0.94 s and 0.28 s; Sonnet 5.6 in a process that was already waiting 0.73 s. So after every line a spare
process is started with the same system prompt and waits for the next one. A spare is used once, so no line can see another.
"""
import json, os, subprocess, threading, time

MODEL = os.environ.get("MODEL", "claude-sonnet-5-6")  # pinned: an alias would swap in a model nobody has checked
FALLBACK = os.environ.get("FALLBACK_MODEL", "opus")   # used by the CLI if MODEL is overloaded or gone
MAX_SPARES = 3      # en->es, es->en, and one more for a second person's setting; ~150 MB each
MAX_AGE = 20 * 60   # replaced before the login token inside can go stale
TIMEOUT = 25
ENV = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_") and k != "ORIGIN_SECRET"}
ENV["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"


def spawn(system):
    cmd = ["claude", "-p", "--model", MODEL, "--fallback-model", FALLBACK, "--effort", "low", "--system-prompt", system,
           "--tools", "", "--setting-sources", "", "--disable-slash-commands", "--strict-mcp-config", "--no-session-persistence",
           "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            text=True, encoding="utf-8", env=ENV, cwd="/tmp")


def ask(p, message):
    """Send one message to a waiting process, return its answer, and end the process."""
    guard = threading.Timer(TIMEOUT, p.kill)
    guard.start()
    try:
        p.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": message}}) + "\n")
        p.stdin.flush()
        for line in p.stdout:
            d = json.loads(line)
            if d.get("type") == "result":
                if d.get("is_error"):
                    raise RuntimeError(str(d.get("result"))[:200])
                return d["result"]
        raise RuntimeError("claude ended without an answer")
    finally:
        guard.cancel()
        end(p)


def end(p):
    p.kill()
    p.stdin.close() if not p.stdin.closed else None
    p.stdout.close()
    p.wait()


class Spares:
    def __init__(self, spawn=spawn, clock=time.time):
        self.spawn, self.clock = spawn, clock
        self.lock = threading.Lock()
        self.waiting = {}  # system prompt -> (process, started), oldest use first

    def take(self, system):
        with self.lock:
            p, born = self.waiting.pop(system, (None, 0))
        if p and (p.poll() is not None or self.clock() - born > MAX_AGE):
            end(p)
            p = None
        return p

    def put(self, system):
        """Have one waiting for `system`; the least recently used setting gives up its place."""
        p = self.spawn(system)
        with self.lock:
            old = [self.waiting.pop(system)[0]] if system in self.waiting else []
            self.waiting[system] = (p, self.clock())
            while len(self.waiting) > MAX_SPARES:
                old.append(self.waiting.pop(next(iter(self.waiting)))[0])
        for q in old:
            end(q)

    def refresh(self):
        with self.lock:
            stale = [s for s, (p, born) in self.waiting.items() if p.poll() is not None or self.clock() - born > MAX_AGE * 0.8]
        for s in stale:
            self.put(s)

    def answer(self, system, message):
        """-> (text, whether a waiting process answered). A spare that fails is retried once from scratch."""
        p = self.take(system)
        threading.Thread(target=self.put, args=(system,), daemon=True).start()
        if p:
            try:
                return ask(p, message), True
            except Exception:
                pass
        return ask(self.spawn(system), message), False

    def keep_fresh(self):
        while True:
            time.sleep(60)
            try:
                self.refresh()
            except Exception as e:
                print("refresh failed:", e, flush=True)
