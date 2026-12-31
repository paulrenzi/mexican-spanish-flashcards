// The small offline translator learned film subtitles and European text: it says tú and "lejía", and takes "aguas" for water.
// These rules put Mexican Spanish into plain Spanish before it reads it, and turn what it writes back into Mexican.

export const sentences = (t) => (t.match(/[^.!?…]+(?:[.!?…]+(?=\s|$)|$)|[^.!?…]*[.!?…](?=\S)[^.!?…]*/g) || [t]).map((s) => s.trim()).filter(Boolean);

const B = "(?<![\\p{L}\\p{N}])", E = "(?![\\p{L}\\p{N}])";
const cased = (to) => (m, ...a) => {
  const g = a.filter((x) => typeof x === "string"), s = to.replace(/\$(\d)/g, (_, n) => a[n - 1] ?? "");
  return /^\p{Lu}/u.test(m) ? s[0].toUpperCase() + s.slice(1) : s;
};
const rules = (list) => list.map(([from, to]) => [new RegExp(B + "(?:" + from + ")" + E, "giu"), cased(to)]);
const run = (t, rs) => rs.reduce((s, [rx, to]) => s.replace(rx, to), t);

// ---------- Spanish as said in Mexico -> Spanish the model knows ----------
const TO_PLAIN = rules([
  ["aguas con", "cuidado con"], ["tope", "reductor de velocidad"], ["topes", "reductores de velocidad"],
  ["h[ií]jole", "vaya"], ["ya mero sale su (\\p{L}+)", "ya casi está su $1"], ["ya mero", "casi"], ["no le hace", "no importa"], ["me paga (mañana|después|luego|al rato|el lunes)", "puede pagarme $1"], ["se fue desde (?:en )?la mañana", "no hay desde esta mañana"], ["al fondo a la", "al final del pasillo a la"], ["se me hace que", "creo que"],
  ["al rato", "más tarde"], ["no hay luz", "no hay electricidad"], ["sin luz", "sin electricidad"], ["(se fue|regresó|volvió|se va) la luz", "$1 la electricidad"],
  ["ahorita", "ahora"], ["cada tercer día", "cada dos días"], ["la cruda (está|es)", "la resaca $1"], ["(tengo|traigo|qué|una) cruda", "$1 resaca"], ["est[áa] cañ[oó]na?", "es muy fuerte"],
  ["tengo feria", "tengo monedas"], ["trae feria", "tiene monedas"], ["trae cambio", "tiene cambio"], ["trae tarjeta", "tiene tarjeta"],
  ["me regala su firma", "puede firmar"], ["me regala", "me da"], ["una vulca(?:nizadora)?", "un taller de neumáticos"], ["la vulca(?:nizadora)?", "el taller de neumáticos"],
  ["se le ponchó la llanta", "su neumático está pinchado"], ["se me ponchó la llanta", "mi neumático está pinchado"], ["ponchada", "pinchada"],
  ["llanta de atrás", "rueda trasera"], ["llantas", "ruedas"], ["llanta", "rueda"], ["le falta aire a la rueda trasera", "la rueda trasera necesita aire"],
  ["cajuela", "maletero"], ["cofre", "capó"], ["carro", "coche"], ["carros", "coches"], ["manejar", "conducir"], ["maneja", "conduce"],
  ["cloro", "lejía"], ["alberca", "piscina"], ["regadera", "ducha"], ["excusado", "inodoro"], ["popote", "pajita"], ["popotes", "pajitas"], ["refri", "nevera"],
  ["trastes", "platos"], ["jerga", "bayeta"], ["cubeta", "cubo"], ["foco", "bombilla"], ["chamarra", "chaqueta"], ["celular", "teléfono móvil"],
  ["lentes", "gafas"], ["gripa", "gripe"], ["un piquete", "una picadura"], ["piquete", "picadura"], ["pica(?=\\s*[?.!]*$)", "es picante"], ["pica (mucho|poco)", "es $1 picante"], ["es mucho picante", "es muy picante"], ["picoso", "picante"], ["picosa", "picante"],
  ["alacrán", "escorpión"], ["sargazo", "algas"], ["pipa de agua", "camión de agua"], ["bolillo", "panecillo"], ["mesero", "camarero"], ["plomero", "fontanero"],
  ["platicar", "hablar"], ["mande(?=\\?)", "perdón"], ["bien (caro|cara|rico|rica|lejos|cerca|frío|fría|caliente)", "muy $1"], ["(qué|está muy|está bien|está) (?:chido|chida|padre)", "$1 genial"],
  ["checar", "revisar"], ["rentar", "alquilar"], ["renta", "alquiler"], ["estacionamiento", "aparcamiento"],
]);
export const beforeSpanish = (t) => run(t, TO_PLAIN);
const TO_AMERICAN = rules([["speed reducer", "speed bump"], ["speed reducers", "speed bumps"], ["every two days", "every other day"], ["every third day", "every other day"], ["till", "until"], ["gonna", "going to"], ["algae", "seaweed"]]);
export const afterEnglish = (t) => run(t, TO_AMERICAN);

// ---------- English the model takes too literally -> English it gets right. "Sir," makes it answer in usted. ----------
const TO_SIMPLE = rules([
  ["every other day", "every two days"], ["(?:a )?jump[- ]?start", "jumper cables"], ["(?:give|get) me a quote", "give me a price"], ["a quote", "a price"],
  ["is all gone", "ran out"], ["we're out of", "we don't have"], ["this outlet", "this power socket"], ["an outlet", "a power socket"], ["the outlet", "the power socket"], ["outlets", "power sockets"],
  ["the breaker", "the electrical switch"], ["keeps tripping", "keeps turning off"], ["fill it up with regular", "fill the tank with regular gasoline"], ["fill it up", "fill the tank"],
  ["pool guy", "pool cleaner"], ["the tooth has to come out", "the tooth has to be removed"], ["finish the (?:whole|full) course", "finish the whole treatment"], ["round up", "round up the total"], ["the ATM ate my card", "the ATM kept my card"], ["the whites", "the white clothes"],
  ["do you go by", "do you pass through"], ["it needs a part", "it needs a spare part"], ["power went out", "electricity went out"], ["power is out", "electricity went out"], ["power's out", "electricity went out"],
]);
const KEEP = /^(I|I'm|I'll|I've|I'd|Mr|Mrs|Ms|Dr)$/;
export function beforeEnglish(t) {
  t = run(t.replace(/’/g, "'"), TO_SIMPLE);
  const w = t.split(/\s/)[0].replace(/[^\w']/g, "");
  return "Sir, " + (KEEP.test(w) || /^[A-Z]{2}/.test(w) || PLACE.test(t) ? t : t[0].toLowerCase() + t.slice(1));
}
const PLACE = /^(Akumal|Tulum|Cancún|Cancun|Cobá|Coba|Cozumel|Playa|Puerto|Bacalar|Mérida|Merida|Mexico|Yal|Xel|Xcaret|Xpu|Chemuyil|Holbox)\b/;

// ---------- What it writes -> what Mexico says ----------
const TO_MEXICAN = rules([
  ["la lejía", "el cloro"], ["lejía", "cloro"], ["la nevera", "el refri"], ["una nevera", "un refri"], ["nevera|frigorífico", "refri"],
  ["ducha", "regadera"], ["duchas", "regaderas"], ["piscina", "alberca"], ["piscinas", "albercas"], ["escorpión", "alacrán"], ["escorpiones", "alacranes"],
  ["(?:un|el) resfriado", "la gripa"], ["resfriado", "gripa"], ["gripe", "gripa"], ["coche", "carro"], ["coches", "carros"], ["inodoro|retrete|váter", "excusado"],
  ["(?:enchufe|toma de corriente|toma de alimentación|tomacorriente)", "contacto"], ["enchufes", "contactos"], ["esta contacto", "este contacto"], ["la contacto", "el contacto"], ["una contacto", "un contacto"],
  ["el grifo", "la llave"], ["un grifo", "una llave"], ["las gafas", "los lentes"], ["unas gafas", "unos lentes"], ["gafas", "lentes"], ["gafas de sol", "lentes de sol"],
  ["zumo", "jugo"], ["patatas", "papas"], ["patata", "papa"], ["el móvil", "el celular"], ["(mi|su|un) móvil", "$1 celular"], ["(el|mi|su|un) teléfono móvil", "$1 celular"],
  ["(?:el|un) neumático pinchado", "una llanta ponchada"], ["neumático pinchado", "llanta ponchada"], ["rueda pinchada", "llanta ponchada"], ["el neumático", "la llanta"], ["un neumático", "una llanta"], ["los neumáticos", "las llantas"], ["pinchazo", "ponchadura"],
  ["conducir", "manejar"], ["conduce", "maneja"], ["conduzco", "manejo"], ["aparcar", "estacionar"], ["aparcamiento", "estacionamiento"], ["camarero", "mesero"], ["camarera", "mesera"], ["fontanero", "plomero"],
  ["ascensor", "elevador"], ["billete de avión", "boleto de avión"], ["pajita", "popote"], ["pajitas", "popotes"], ["cada dos días", "cada tercer día"], ["un día sí y otro no", "cada tercer día"],
  ["(lavar?|lave|limpie|limpiar) los platos", "$1 los trastes"], ["platos limpios", "trastes limpios"], ["armario", "clóset"], ["(?:el|del) maletero", "la cajuela"], ["el cubo", "la cubeta"], ["un cubo", "una cubeta"], ["la bombilla", "el foco"], ["una bombilla", "un foco"],
  ["el ordenador", "la computadora"], ["(mi|un) ordenador", "$1 computadora"], ["un computadora", "una computadora"], ["el alquiler", "la renta"], ["de alquiler", "de renta"], ["alquilar", "rentar"], ["cacahuetes", "cacahuates"], ["autobús", "camión"], ["(?:sólo|solo) dinero en efectivo", "solo efectivo"], ["sólo", "solo"], ["demasiado picante", "muy picante"],
  ["cables de puente|cables de arranque", "que me pasen corriente"], ["allanada", "robada"],
]);
const FEM = [["cansado", "cansada"], ["casado", "casada"], ["alérgico", "alérgica"], ["diabético", "diabética"], ["perdido", "perdida"], ["preocupado", "preocupada"], ["enfermo", "enferma"], ["mareado", "mareada"], ["embarazado", "embarazada"], ["listo", "lista"], ["seguro", "segura"], ["solo", "sola"], ["soltero", "soltera"], ["vegetariano", "vegetariana"], ["encantado", "encantada"], ["quemado", "quemada"], ["americano", "americana"], ["jubilado", "jubilada"]];
export function afterSpanish(t, me) {
  t = t.replace(/^([¡¿]?)\s*se[ñn]or[,.]?\s*/i, "$1").replace(/,?\s*señor(?=[.?!]*$)/i, "");
  t = run(t, TO_MEXICAN);
  if (me === "f") t = t.replace(new RegExp(B + "(estoy|soy|me siento|y)((?:\\s(?:muy|un poco|y|estoy|soy))*)\\s(\\p{L}+)", "giu"), (m, v, mid, w) => {
    if (v.toLowerCase() === "y" && !/\b(?:estoy|soy|me siento)\b/i.test(t)) return m;
    const f = FEM.find(([a]) => a === w.toLowerCase());
    return f ? `${v}${mid} ${f[1]}` : m;
  });
  return t.replace(/^([¡¿]?)(\p{Ll})/u, (_, p, c) => p + c.toUpperCase());
}
