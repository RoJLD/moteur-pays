// The dated rules of modules/regles, for the browser. tests/test_simulateur.py keeps the two identical.
const auPas = (x, pas, bas) => {
  // 12 significant figures: 2.675 / 0.01 must count as 267.5, not as a hair below it.
  const net = (v) => +v.toPrecision(12), q = net(net(x) / pas);
  return net((bas ? Math.floor(q) : Math.sign(q) * Math.floor(Math.abs(q) + 0.5)) * pas);
};
const FONCTIONS = {
  min: Math.min, max: Math.max, abs: Math.abs, puissance: Math.pow,
  arrondi: (x, pas = 1) => auPas(x, pas, false), tronque: (x, pas = 1) => auPas(x, pas, true),
};
const OPERATIONS = {
  "+": (a, b) => a + b, "-": (a, b) => a - b, "*": (a, b) => a * b, "/": (a, b) => a / b,
  "<": (a, b) => a < b, "<=": (a, b) => a <= b, ">": (a, b) => a > b, ">=": (a, b) => a >= b, "==": (a, b) => a == b, "!=": (a, b) => a != b,
};
const appliquerBareme = (tranches, x) =>
  tranches.reduce((t, [bas, taux], i) => t + (x > bas ? taux * (Math.min(x, i + 1 < tranches.length ? tranches[i + 1][0] : Infinity) - bas) : 0), 0);

// `change`: {parametres: {code: value}, baremes: {code: brackets}}. `personnes`: [{data}]. One household, called "foyer".
function calculerFoyer(loi, change, personnes, foyer) {
  const memoire = new Map();
  const parametre = (n) => change?.parametres?.[n] ?? loi.parametres[n].valeur;
  function valeur(nom, qui) {
    const cle = nom + "|" + qui;
    if (memoire.has(cle)) return memoire.get(cle);
    const v = nom in loi.donnees ? (qui === "foyer" ? foyer : personnes[qui])[nom] ?? loi.donnees[nom].defaut : lire(loi.regles[nom].valeur, qui);
    memoire.set(cle, v);
    return v;
  }
  function lire(n, qui) {
    const v = (x) => lire(x, qui);
    switch (n[0]) {
      case "nb": return n[1];
      case "nom": return n[1] in loi.parametres ? parametre(n[1]) : valeur(n[1], qui);
      case "groupe": return valeur(n[2], "foyer");
      case "op": return OPERATIONS[n[1]](+v(n[2]), +v(n[3]));
      case "neg": return -v(n[1]);
      case "non": return !v(n[1]);
      case "et": return n.slice(1).every(v);
      case "ou": return n.slice(1).some(v);
      case "si": return v(n[1]) ? v(n[2]) : v(n[3]);
      case "compare": {
        const x = n[2].map((y) => +v(y));
        return n[1].every((o, i) => OPERATIONS[o](x[i], x[i + 1]));
      }
      case "appel":
        if (n[1] === "bareme") return appliquerBareme(change?.baremes?.[n[2]] ?? loi.baremes[n[2]].valeur, v(n[3][0]));
        if (n[1] === "nombre") return personnes.length;
        if (n[1] === "somme") return personnes.reduce((t, _, i) => t + +valeur(n[2], i), 0);
        if (n[1] === "compte") return personnes.filter((_, i) => valeur(n[2], i)).length;
        return FONCTIONS[n[1]](...n[3].map(v));
    }
    throw new Error("formula: " + n[0]);
  }
  return valeur;
}

// A typical household of packs/<code>/regles/cas_types.toml. Its wage follows today's Smic, not the reform's.
function personnesDe(loi, cas) {
  const smic = (loi.parametres.smic_horaire.valeur * 35 * 52) / 12;
  return [
    ...cas.adultes.map(({ smic: part, ...a }) => (part == null ? a : { ...a, salaire_brut: +(part * smic).toFixed(2) })),
    ...cas.enfants.map((age) => ({ enfant: true, age })),
  ];
}
const foyerDe = (cas) => ({ couple: cas.adultes.length === 2, ...Object.fromEntries(cas.foyer || []) });
