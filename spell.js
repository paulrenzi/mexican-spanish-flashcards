// What a line says out loud: numbers, prices, times and abbreviations as Spanish words. The voice would read "$50" as "dólar cincuenta".
(() => {
  const ONES = "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciséis diecisiete dieciocho diecinueve veinte veintiuno veintidós veintitrés veinticuatro veinticinco veintiséis veintisiete veintiocho veintinueve".split(" ");
  const TENS = ["", "", "", "treinta", "cuarenta", "cincuenta", "sesenta", "setenta", "ochenta", "noventa"];
  const HUNDREDS = ["", "ciento", "doscientos", "trescientos", "cuatrocientos", "quinientos", "seiscientos", "setecientos", "ochocientos", "novecientos"];
  const short = (s) => s.replace(/veintiuno$/, "veintiún").replace(/uno$/, "un"); // veintiún mil, un peso
  function words(n) {
    if (n < 30) return ONES[n];
    if (n < 100) return TENS[Math.floor(n / 10)] + (n % 10 ? " y " + ONES[n % 10] : "");
    if (n === 100) return "cien";
    if (n < 1000) return HUNDREDS[Math.floor(n / 100)] + (n % 100 ? " " + words(n % 100) : "");
    if (n < 1e6) { const k = Math.floor(n / 1000); return (k === 1 ? "mil" : short(words(k)) + " mil") + (n % 1000 ? " " + words(n % 1000) : ""); }
    const m = Math.floor(n / 1e6);
    return (m === 1 ? "un millón" : short(words(m)) + " millones") + (n % 1e6 ? " " + words(n % 1e6) : "");
  }
  const digits = (s) => [...s].map((d) => ONES[+d]).join(" ");
  const minutes = (m) => (!+m ? "" : +m === 30 ? " y media" : +m === 15 ? " y cuarto" : " " + (m[0] === "0" ? "cero " : "") + words(+m));
  const SHORT = { "sr.": "señor", "sra.": "señora", "srta.": "señorita", "dr.": "doctor", "dra.": "doctora", "ud.": "usted", "uds.": "ustedes", "av.": "avenida", "c.p.": "código postal", "etc.": "etcétera", "a.m.": "de la mañana", "p.m.": "de la tarde", "núm.": "número", km: "kilómetros", kg: "kilos", ml: "mililitros", mg: "miligramos", cm: "centímetros", mm: "milímetros", "wi-fi": "guaifai", wifi: "guaifai", whatsapp: "guatsap", ok: "okey" };
  // me: "m" or "f" says only that half of "perdido / perdida"; without it, both are said.
  const own = (t, me) => (me ? t.replace(/(\p{L}+)o\s\/\s\1a(?!\p{L})/giu, (_, stem) => stem + (me === "m" ? "o" : "a")) : t);
  window.oraleSpell = (t, me) => own(t.normalize("NFC"), me).replace(/\s*\([^)]*\)/g, "").replace(/…|\.\.\./g, " ").replace(/\s\/\s/g, ", ")
    .replace(/(?<![\p{L}])(a\.m\.|p\.m\.|c\.p\.|sr\.|sra\.|srta\.|dr\.|dra\.|uds?\.|av\.|etc\.|núm\.|km|kg|ml|mg|cm|mm|wi-fi|wifi|whatsapp|ok)(?![\p{L}])/giu, (m) => SHORT[m.toLowerCase()])
    .replace(/(\d)[, ](?=\d{3}(?!\d))/g, "$1")
    .replace(/\b1\/2\b(?=\s+\p{L}+a\b)/gu, "media").replace(/\b1\/2\b/g, "medio")
    .replace(/(\d)\s*([ap])m\b/gi, (_, d, x) => d + (x.toLowerCase() === "a" ? " de la mañana" : " de la tarde"))
    .replace(/\b(\d{1,2}):(\d{2})\b/g, (_, h, m) => (+h === 1 ? "una" : words(+h)) + minutes(m))
    .replace(/\$\s*(\d+)(?:\.(\d{2}))?(\s*(?:pesos|dólares))?/g, (_, n, c, u) => `${short(words(+n))} ${u ? u.trim() : +n === 1 ? "peso" : "pesos"}${+c ? ` con ${words(+c)} centavos` : ""}`)
    .replace(/(\d+)\s*%/g, (_, n) => words(+n) + " por ciento").replace(/(\d+)\s*°\s*C?/g, (_, n) => words(+n) + " grados ")
    .replace(/(\d+)\.(\d+)/g, (_, a, b) => words(+a) + " punto " + (b[0] === "0" ? digits(b) : words(+b)))
    .replace(/(\d+)(?=\s+(?:pesos?|dólar(?:es)?|años?|días?|minutos?|segundos?|kilos?|kilómetros?|metros?|litros?|mes(?:es)?)\b)/g, (n) => (n.length > 7 ? digits(n) : short(words(+n))))
    .replace(/\d+/g, (n) => (n.length > 7 || (n[0] === "0" && n.length > 1) ? digits(n) : words(+n)))
    .replace(/&/g, " y ").replace(/\s+([,.;:!?])/g, "$1").replace(/\s+/g, " ").trim();
})();
