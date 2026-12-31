// onnxruntime copies a model file about three times while it parses it, which is what makes an iPhone close the page.
// So: a stub of the same model whose big weights are "external data", pointing at the byte offsets where they already sit
// in the original .onnx. The runtime parses the small stub and copies each weight once, straight out of the original.
const MIN = 1024;
const varint = (n) => { const o = []; do { o.push((n % 128) | (n > 127 ? 128 : 0)); n = Math.floor(n / 128); } while (n); return Buffer.from(o); };
const field = (no, body) => Buffer.concat([varint(no * 8 + 2), varint(body.length), body]);
const pair = (k, v) => field(13, Buffer.concat([field(1, Buffer.from(k)), field(2, Buffer.from(String(v)))]));

export function stub(file) {
  let moved = 0;
  // Which fields to look inside: model.graph, graph.initializer, graph.node, node.attribute, attribute.g
  const INSIDE = { model: { 7: "graph" }, graph: { 1: "node", 5: "tensor" }, node: { 5: "attr" }, attr: { 6: "graph" }, tensor: {} };
  const read = (p) => { let n = 0, m = 1, b; do { b = file[p++]; n += (b & 127) * m; m *= 128; } while (b & 128); return [n, p]; };
  function walk(kind, p, end) {
    const out = [], ext = [];
    while (p < end) {
      const at = p; let tag, len;
      [tag, p] = read(p);
      const no = Math.floor(tag / 8), wire = tag % 8;
      if (wire === 0) [, p] = read(p); else if (wire === 1) p += 8; else if (wire === 5) p += 4;
      else {
        [len, p] = read(p);
        const from = p; p += len;
        if (INSIDE[kind][no]) { out.push(field(no, walk(INSIDE[kind][no], from, p))); continue; }
        if (kind === "tensor" && no === 9 && len >= MIN) { ext.push(pair("location", "w"), pair("offset", from), pair("length", len), Buffer.from([14 * 8, 1])); moved += len; continue; }
      }
      out.push(file.subarray(at, p));
    }
    return Buffer.concat([...out, ...ext]);
  }
  return { data: walk("model", 0, file.length), moved };
}
