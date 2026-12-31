// Where the offline pack is kept: IndexedDB, one record per 8 MB part, keyed by the part's SHA-256.
// Not Cache Storage: in a test, WebKit (the iPhone's browser engine) had lost 250 MB put there after a restart, and kept it here.
let db = null;
const open = () => (db ??= new Promise((ok, no) => {
  const r = indexedDB.open("orale-offline", 1);
  r.onupgradeneeded = () => r.result.createObjectStore("parts");
  r.onsuccess = () => { r.result.onclose = () => (db = null); r.result.onversionchange = () => { r.result.close(); db = null; }; ok(r.result); };
  r.onerror = () => { db = null; no(r.error); };
}));
async function run(mode, fn, again = true) {
  try {
    const d = await open();
    return await new Promise((ok, no) => {
      const t = d.transaction("parts", mode), r = fn(t.objectStore("parts"));
      t.oncomplete = () => ok(r.result);
      t.onabort = t.onerror = () => no(t.error || r.error || new Error("storage failed"));
    });
  } catch (e) {
    if (!again || e?.name === "QuotaExceededError") throw e;
    db = null; // an iPhone drops the connection when the app has been in the background
    return run(mode, fn, false);
  }
}
export const keys = () => run("readonly", (s) => s.getAllKeys());
export const get = (k) => run("readonly", (s) => s.get(k));
export const put = (k, buf) => run("readwrite", (s) => s.put(buf, k));
export const del = (k) => run("readwrite", (s) => s.delete(k));
export const clear = () => run("readwrite", (s) => s.clear());
