// node record_lines.cjs OUT.json: what each voice has to say, for record_phrases.py. The woman's voice also serves when nobody has
// picked man or woman, so it says "perdido, perdida" as well as "perdida".
const fs = require("fs"), path = require("path"), root = path.join(__dirname, "../..");
global.window = {};
eval(fs.readFileSync(path.join(root, "spell.js"), "utf8"));
const P = new Function(fs.readFileSync(path.join(root, "phrases.js"), "utf8") + ";return PHRASES")();
const say = (...who) => [...new Set(who.flatMap((me) => P.flatMap((p) => [p.es, p.tu]).filter(Boolean).map((l) => window.oraleSpell(l, me))))];
const lines = { f: say("", "f"), m: say("m") };
fs.writeFileSync(process.argv[2], JSON.stringify(lines));
console.log(lines.f.length, "for her,", lines.m.length, "for him;", lines.m.filter((l) => !say("").includes(l)).join(" | "));
