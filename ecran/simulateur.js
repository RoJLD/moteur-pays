// A reform read by the circuit and by the forty groups of households. tests/test_simulateur.py keeps it identical to
// modules/reformes and modules/menages. `mesures`: [{levier, montant, debut, annees, fin, part}], amounts as in plans/.
// `part` names a share, or gives EUR per consumption unit for each fifth and kind of family.
function marchesDe(D, mesures) {
  const premiere = D.trajectoire.annees[0], sortie = [];
  for (const m of mesures) {
    const [mesure, part] = D.correspondances[m.levier];
    const cle = m.part || part, circuit = mesure === "impot_menages" && D.hors_salaires.includes(cle) ? "prestations" : mesure; // Part.circuit
    const poser = (annee, x) => sortie.push({ mesure, circuit, part: cle, an: Math.max(0, annee - premiere), montant: -x });
    for (let i = 0; i < m.annees; i++) poser(m.debut + i, m.montant / m.annees);
    if (m.fin != null) poser(m.fin + 1, -m.montant);
  }
  return sortie;
}

// The same reform quarter by quarter, each step taken on 1 January: `debut` is the rank of its first quarter.
function parTrimestre(D, mesures) {
  const marches = marchesDe(D, mesures).filter((m) => m.an < D.trajectoire.annees.length), n = 4 * D.trajectoire.annees.length;
  const champs = Object.keys(Object.values(D.trimestres)[0]), series = Object.fromEntries(champs.map((x) => [x, Array(n).fill(0)]));
  for (const m of marches)
    for (const x of champs) for (let t = 4 * m.an; t < n; t++) series[x][t] += m.montant * D.trimestres[m.circuit][x][t - 4 * m.an];
  return { debut: 4 * Math.min(...marches.map((m) => m.an)), series };
}
// The quarters where an effect is largest, reaches half of that, and changes sign: modules/circuit/trimestre.reperes.
function reperesDe(serie) {
  const haut = Math.max(...serie.map(Math.abs)), vu = (x) => Math.abs(x) >= 0.005, trouver = (test) => { const i = serie.findIndex(test); return i < 0 ? null : i; };
  if (!(haut >= 0.005)) return { sommet: null, moitie: null, bascule: null };
  const sommet = trouver((x) => Math.abs(x) === haut), debut = trouver(vu);
  return {
    sommet, moitie: trouver((x) => x * serie[sommet] > 0 && Math.abs(x) >= haut / 2),
    bascule: trouver((x, i) => i > debut && x * serie[debut] < 0 && vu(x)),
  };
}

function partager(D, part) {
  const q = Object.keys(D.quintiles), t = Object.keys(D.types), x = D.groupes.map((g) => g[3] * part[q.indexOf(g[0]) * t.length + t.indexOf(g[1])]);
  const total = x.reduce((a, b) => a + b, 0);
  return x.map((v) => (v * D.pib_menages) / 100 / total);
}

// Debt moves the State's long rate, which holds activity back, which adds to debt: modules/circuit/boucle.py.
function boucler(D, activite, lien) {
  const prix = activite.map((e) => (e.pib_valeur - e.pib) / 100), sans = projeter(D.depart, D.trajectoire);
  const taux_long_an = prix.map(() => 0), pertes = prix.map(() => 0);
  const solde_an = activite.map((e) => (e.solde_public - D.depart.recettes * e.pib) / 100);
  const prix_an = prix.map((p, i) => (1 + p) / (1 + (i ? prix[i - 1] : 0)) - 1);
  const endetter = () => projeter(D.depart, D.trajectoire, { solde_an, activite_an: activite.map((e, i) => e.pib / 100 - pertes[i]), prix_an, taux_long_an });
  for (let i = 1; i < prix.length; i++) {
    taux_long_an[i] = lien.reaction * (endetter()[i - 1].ratio - sans[i - 1].ratio);
    for (let j = 1; j <= i; j++) pertes[i] += (taux_long_an[j] - taux_long_an[j - 1]) * lien.frein[Math.min(i - j, lien.frein.length - 1)];
  }
  return endetter().map((a, i) => ({ pib: activite[i].pib - 100 * pertes[i], dette: 100 * (a.ratio - sans[i].ratio), ratio: 100 * a.ratio, taux: 100 * taux_long_an[i], frein: -100 * pertes[i] }));
}

function reformer(D, mesures) {
  const annees = D.trajectoire.annees, T = annees.length, marches = marchesDe(D, mesures);
  const activite = annees.map((annee, t) => {
    const e = { annee, pib: 0, emploi: 0, prix_consommation: 0, solde_public: 0, pib_valeur: 0, pib_dsge: 0, emploi_dsge: 0 };
    for (const m of marches)
      if (t >= m.an) for (const x in D.noyaux.activite[m.circuit]) e[x] += m.montant * D.noyaux.activite[m.circuit][x][t - m.an];
    return e;
  });
  const haut = boucler(D, activite, D.lien_haut)[T - 1];
  boucler(D, activite, D.lien).forEach((r, i) => Object.assign(activite[i], r));

  const depart = D.groupes.map(() => 0), apres = [...depart], services = [...depart];
  let cout = 0;
  for (const m of marches) {
    if (m.an >= T) continue;
    const jour = D.noyaux.depart[m.mesure], choisie = Array.isArray(m.part) ? partager(D, m.part) : jour[m.part] || jour.actuelle;
    const aujourdhui = D.noyaux.depart[m.circuit].actuelle, plus_tard = D.noyaux.apres[m.circuit][T - 1 - m.an];
    cout += m.montant;
    D.groupes.forEach((_, i) => {
      depart[i] += m.montant * choisie[i];
      apres[i] += m.montant * (plus_tard[i] + choisie[i] - aujourdhui[i]);
      if (m.mesure === "fonctionnement") services[i] += m.montant * D.noyaux.services[i];
    });
  }
  return { activite, haut, cout, depart, apres, services };
}

// {fifth or kind: [euros a year per consumption unit, % of income]}. `champ`: 0 for the fifth, 1 for the kind.
function resumerGroupes(D, argent, champ) {
  const s = {};
  D.groupes.forEach((g, i) => {
    const x = (s[g[champ]] ||= [0, 0, 0]);
    x[0] += argent[i]; x[1] += g[3]; x[2] += g[4];
  });
  return Object.fromEntries(Object.entries(s).map(([k, [a, u, r]]) => [k, [(1e6 * a) / u, (100 * a) / r]]));
}
// Share of households, in %, whose group gains, then loses, more than 0.1 % of its income.
function gagnantsPerdants(D, argent) {
  const total = D.groupes.reduce((t, g) => t + g[2], 0), part = (test) => (100 * D.groupes.reduce((t, g, i) => t + (test((100 * argent[i]) / g[4]) ? g[2] : 0), 0)) / total;
  return [part((x) => x > 0.1), part((x) => x < -0.1)];
}
// The same reform read by one school of hypotheses/ecoles: [GDP in %, debt in points], each year.
function lireParEcole(D, mesures, ecole) {
  const a = D.trajectoire.annees, zero = a.map(() => 0);
  const monde = { activite_an: zero, croissance_an: zero, prix_an: zero, taux_an: zero, emprunts_an: zero, part_indexee: 0, repercussion_prix: 1 };
  const [avec, sans] = [mesures, []].map((m) => projeter(D.depart, D.trajectoire, reglagesDuPlan(m, ecole, monde, D.vieux, a, D.depart.recettes)));
  return avec.map((x, i) => [100 * (x.pib / sans[i].pib - 1), 100 * (x.ratio - sans[i].ratio)]);
}
// Euros won or lost over the rest of life by year of birth, and points of debt in 2070, if the measures last and activity does not react.
function parNaissance(D, mesures) {
  const N = D.naissances, total = [...N.annees, 0].map(() => 0);
  for (const m of marchesDe(D, mesures)) {
    if (m.an >= D.trajectoire.annees.length) continue;
    const effets = N.effets[N.postes[m.mesure][m.part === "retraites" ? "retraites" : "actuelle"]][m.an];
    effets.forEach((x, i) => (total[i] += m.montant * x));
  }
  return { effets: total.slice(0, -1), dette: total.at(-1) };
}
