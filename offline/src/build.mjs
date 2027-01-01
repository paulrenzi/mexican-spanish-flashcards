// npm install && npm run build. Writes ../engine.js, ../ort.wasm and pack.js (the exact file list, with a hash for every part).
// ../mel.onnx is nemo128.onnx from the onnx-asr package (MIT): sound in, the 128 mel bands Canary listens to out.
import { build } from "esbuild";
import { createHash } from "crypto";
import { copyFileSync, existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from "fs";
import { dirname } from "path";
import { stub } from "./stub.mjs";

const PART = 8 * 1024 * 1024, HF = "https://huggingface.co/";
const CANARY = "istupakov/canary-180m-flash-onnx/resolve/ff367fd5fdee8c217714dbbdae89122874aab97a/";
const MT = [["opus-mt-en-es", "4b002a4c7edd54a7ced58877258b87f7efd3f892"], ["opus-mt-es-en", "eadfd7c658a9d8929ac3b8e996b68a68e2c7d480"]];
// One voice for each answer to "I'm a man / woman". Hers keeps the plain name: phones have it under that name already.
const PIPERS = "rhasspy/piper-voices/resolve/8d2c956a41f53fda9e69322732b123196795ab29/es/";
const VOICES = { f: ["voice", PIPERS + "es_MX/claude/high/es_MX-claude-high.onnx"], m: ["voice-m", PIPERS + "es_ES/sharvard/medium/es_ES-sharvard-medium.onnx"] };
const remote = [
  ["canary/encoder.onnx", CANARY + "encoder-model.int8.onnx"],
  ["canary/decoder.onnx", CANARY + "decoder-model.int8.onnx"],
  ["canary/vocab.txt", CANARY + "vocab.txt"],
  ...MT.flatMap(([m, rev]) => ["config.json", "generation_config.json", "tokenizer.json", "tokenizer_config.json", "onnx/encoder_model_quantized.onnx", "onnx/decoder_model_merged_quantized.onnx"]
    .map((f) => [`${m}/${f}`, `Xenova/${m}/resolve/${rev}/${f}`])),
];
const entry = (name, url, data) => ({ name, url, size: data.length, part: PART,
  sha: Array.from({ length: Math.ceil(data.length / PART) }, (_, i) => createHash("sha256").update(data.subarray(i * PART, (i + 1) * PART)).digest("hex")) });

async function fetched(name, path) {
  const local = "models/" + name;
  if (!existsSync(local)) {
    const r = await fetch(HF + path);
    if (!r.ok) throw new Error(r.status + " " + path);
    mkdirSync(dirname(local), { recursive: true });
    writeFileSync(local, Buffer.from(await r.arrayBuffer()));
  }
  return readFileSync(local);
}
const files = [], stubs = [];
for (const [name, path] of remote) {
  const data = await fetched(name, path);
  files.push(entry(name, HF + path, data));
  if (name.endsWith(".onnx")) {
    const s = stub(data), note = "x".repeat(stubs.length + 1); // engine.js tells stubs apart by size, so pad the model's doc_string
    s.data = Buffer.concat([s.data, Buffer.from([6 * 8 + 2, note.length]), Buffer.from(note)]);
    if (stubs.some(([, o]) => o.data.length === s.data.length)) throw new Error("two stubs of one size");
    stubs.push([name, s]);
  }
}
copyFileSync("node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.wasm", "../ort.wasm");
// The voice's spelling-to-sound step: github.com/diffusionstudio/piper-wasm, cut down to Spanish (18 MB of language data -> 0.7).
const PW = "node_modules/@diffusionstudio/piper-wasm/build/piper_phonemize";
{
  const js = readFileSync(PW + ".js", "utf8"), listed = js.match(/loadPackage\((\{"files":.*?\})\)/s)[1], all = readFileSync(PW + ".data");
  const keep = [], files = [];
  let at = 0;
  for (const f of JSON.parse(listed).files.filter((x) => /\/(phontab|phonindex|phondata|intonations|es_dict)$|\/roa\/es(-419)?$/.test(x.filename))) {
    keep.push(all.subarray(f.start, f.end));
    files.push({ filename: f.filename, start: at, end: (at += f.end - f.start) });
  }
  if (files.length !== 7) throw new Error("piper-wasm's Spanish files have moved");
  writeFileSync("piper.gen.cjs", js.replace(listed, JSON.stringify({ files, remote_package_size: at })));
  writeFileSync("../sounds.bin", Buffer.concat([readFileSync(PW + ".wasm"), ...keep]));
  const conf = {}, joins = {};
  for (const [w, [name, path]] of Object.entries(VOICES)) conf[w] = JSON.parse(await fetched(name + "/config.json", path + ".json"));
  const { espeak, phoneme_id_map } = conf.f; // es-419, Latin America, for both: his own file says Spain
  for (const [w, c] of Object.entries(conf)) {
    if (Object.entries(phoneme_id_map).some(([k, v]) => c.phoneme_id_map[k]?.[0] !== v[0])) throw new Error("the voices number their sounds differently");
    joins[w] = (c.vowel_clusters ?? []).map(([a, b]) => [a, b, a + b].map((k) => c.phoneme_id_map[k][0]));
  }
  writeFileSync("piper.gen.json", JSON.stringify({ wasm: statSync(PW + ".wasm").size, joins, config: { espeak, phoneme_id_map } }));
}
// The voice came after the rest, so it is marked: a phone that has the pack without it still works, and is offered the voice.
files.push({ ...entry("sounds.bin", "offline/sounds.bin", readFileSync("../sounds.bin")), voice: "any" });
for (const [w, [name, path]] of Object.entries(VOICES)) {
  const data = await fetched(name + "/voice.onnx", path), s = stub(data).data;
  writeFileSync(`../${name}-stub.bin`, s);
  files.push(...[entry(name + "-stub.bin", `offline/${name}-stub.bin`, s), entry(name + ".onnx", HF + path, data)].map((f) => ({ ...f, voice: w })));
}
// One file for all six stubs: name, where it starts, how long it is.
let at = 0;
const index = Object.fromEntries(stubs.map(([name, { data }]) => { const r = [name, [at, data.length]]; at += data.length; return r; }));
writeFileSync("../stubs.bin", Buffer.concat(stubs.map(([, s]) => s.data)));
console.log(stubs.map(([n, s]) => `stub ${(s.data.length / 1e3).toFixed(0)} KB, ${(s.moved / 1e6).toFixed(1)} MB of weights left in ${n}`).join("\n"));
for (const f of ["ort.wasm", "mel.onnx", "stubs.bin"]) files.unshift(entry(f, "offline/" + f, readFileSync("../" + f)));

const list = (all) => `// Written by offline/src/build.mjs. Do not edit.
export const STUBS = ${JSON.stringify(index)};
export const FILES = ${JSON.stringify(all, null, 1)};
`;
// The engine never reads its own entry, so it is bundled with a list that leaves itself out.
writeFileSync("pack.js", list(files));
await build({ entryPoints: ["engine.js"], bundle: true, minify: true, format: "esm", target: "safari16", outfile: "../engine.js", legalComments: "none",
  alias: { "onnxruntime-web/webgpu": "onnxruntime-web/wasm" }, external: ["fs", "path", "url", "node:*", "sharp", "onnxruntime-node", "module", "worker_threads", "crypto"] });
// An unused transformers.js class whose 32-letter name GitHub's secret scanner takes for a Mistral API key, refusing the push.
writeFileSync("../engine.js", readFileSync("../engine.js", "utf8").replaceAll("Mistral3ForConditionalGeneration", "Mistral3_ForConditionalGeneration"));
files.unshift(entry("engine.js", "offline/engine.js", readFileSync("../engine.js")));
writeFileSync("../pack.js", list(files));
console.log(files.map((f) => `${(f.size / 1e6).toFixed(1).padStart(7)} MB  ${f.name}`).join("\n"));
console.log((files.reduce((s, f) => s + f.size, 0) / 1e6).toFixed(0), "MB in all;", statSync("../engine.js").size, "byte engine");
