// mx-voice: the public half of voice dictation.
//   POST /stt?lang=es|en   body = the browser's own recording (the origin decodes it) -> {text}
//   POST /translate        {"text", "from": "en"|"es", "me": "m"|"f"|"", "ctx": [{from,text,out}]} -> {text, ms}
//   POST /tts              {"text", "me"}: Spanish, numbers written out -> audio/mpeg, in a man's voice if me is "m"
//   POST /played           {"ok", "why", ...}: did the speaker button make a sound? Only logged.
// All forward to the claude-dev origin with the shared secret, over the ORIGIN binding (Workers VPC -> Cloudflare Tunnel
// mx-voice-origin -> 127.0.0.1:8791; the origin has no public hostname): /stt runs Parakeet on its CPU (free, no quota),
// /translate runs claude -p on the Max plan. No Anthropic key lives here, by rule.

const ALLOWED = ["https://paulrenzi.github.io", "http://localhost:8765"];
const MAX_AUDIO = 1_000_000; // ~30 s of 16 kHz mono 16-bit WAV
const MAX_TEXT = 400;
const MAX_SPOKEN = 900;
const MAX_CTX = 4; // earlier lines sent along so "it" and "the red one" make sense

function cors(req) {
  const o = req.headers.get("Origin");
  return {
    "Access-Control-Allow-Origin": ALLOWED.includes(o) ? o : ALLOWED[0],
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Max-Age": "86400",
    Vary: "Origin",
  };
}
const json = (req, code, obj) =>
  new Response(JSON.stringify(obj), { status: code, headers: { "Content-Type": "application/json; charset=utf-8", ...cors(req) } });

const connected = (env) => !!(env.ORIGIN && env.ORIGIN_SECRET);

async function stt(req, env, url) {
  if (!connected(env)) return json(req, 503, { error: "origin_not_connected" });
  const lang = url.searchParams.get("lang");
  if (lang !== "es" && lang !== "en") return json(req, 400, { error: "lang must be es or en" });
  const buf = await req.arrayBuffer();
  if (!buf.byteLength || buf.byteLength > MAX_AUDIO) return json(req, 413, { error: "audio empty or longer than ~30 s" });
  const type = (req.headers.get("Content-Type") || "application/octet-stream").slice(0, 100);
  return forward(req, env, "/stt?lang=" + lang, type, buf);
}

async function forward(req, env, path, type, body) {
  const r = await env.ORIGIN.fetch("http://127.0.0.1:8791" + path, {
    method: "POST",
    headers: { "Content-Type": type, "X-Origin-Secret": env.ORIGIN_SECRET },
    body,
  }).catch(() => null);
  if (!r) return json(req, 502, { error: "origin_unreachable" });
  if (r.ok && r.headers.get("Content-Type") === "audio/mpeg") return new Response(r.body, { headers: { "Content-Type": "audio/mpeg", ...cors(req) } });
  const d = await r.json().catch(() => ({ error: "origin_bad_reply" }));
  return json(req, r.ok ? 200 : r.status === 503 ? 503 : 502, d);
}

async function translate(req, env) {
  if (!connected(env)) return json(req, 503, { error: "origin_not_connected" });
  let body;
  try { body = await req.json(); } catch { return json(req, 400, { error: "bad json" }); }
  const text = String(body.text || "").trim();
  if (!text || text.length > MAX_TEXT || (body.from !== "en" && body.from !== "es")) return json(req, 400, { error: "need text and from en|es" });
  const me = body.me === "m" || body.me === "f" ? body.me : "";
  const ctx = (Array.isArray(body.ctx) ? body.ctx : []).slice(-MAX_CTX)
    .filter((t) => t && (t.from === "en" || t.from === "es") && t.text)
    .map((t) => ({ from: t.from, text: String(t.text).slice(0, MAX_TEXT), out: String(t.out || "").slice(0, MAX_TEXT) }));
  return forward(req, env, "/translate", "application/json", JSON.stringify({ text, from: body.from, me, ctx }));
}

async function small(req, env, path) {
  if (!connected(env)) return json(req, 503, { error: "origin_not_connected" });
  const raw = await req.text();
  let body;
  try { body = JSON.parse(raw); } catch { return json(req, 400, { error: "bad json" }); }
  if (raw.length > 4000 || (path === "/tts" && !(body.text && String(body.text).length <= MAX_SPOKEN))) return json(req, 400, { error: "need text" });
  return forward(req, env, path, "application/json", raw);
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: cors(req) });
    if (req.method === "GET" && url.pathname === "/") return json(req, 200, { ok: true, origin: connected(env) });
    if (req.method !== "POST" || !["/stt", "/translate", "/tts", "/played"].includes(url.pathname)) return json(req, 404, { error: "not found" });
    if (url.pathname === "/stt") return stt(req, env, url);
    if (url.pathname === "/tts" || url.pathname === "/played") return small(req, env, url.pathname);
    // Only translation spends the Max plan, so only it is capped per IP.
    const ip = req.headers.get("CF-Connecting-IP") || "?";
    const { success } = await env.LIMIT.limit({ key: ip });
    if (!success) return json(req, 429, { error: "rate_limited", detail: "Too many requests; wait a minute." });
    return translate(req, env);
  },
};
