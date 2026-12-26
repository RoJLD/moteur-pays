// What new rules cost, on the sample of modules/foyers. tests/test_simulateur.py keeps it identical to modules/foyers/cout.py.
const PRESTATIONS_SAUF_RENTREE = ["allocations_familiales", "complement_familial", "allocation_jeune_enfant", "minimum_vieillesse", "rsa", "prime_activite"];

// One household under one set of rules: yearly amounts, benefits already multiplied by the share of households that claim.
function appliquerFoyer(D, m, change) {
  const enfants = m.enfants.map((age) => ({ enfant: true, age }));
  const calcul = (adultes, petits, couple, seul) =>
    calculerFoyer(D.loi, change, [...adultes.map((i) => m.adultes[i]), ...petits], {
      couple, en_concubinage: seul, autres_revenus: adultes.reduce((t, i) => t + m.autres[i], 0), aide_ou_sans_loyer: m.aide_logement,
      revenus_du_capital: adultes[0] === 0 ? m.capital : 0, autres_demi_parts: adultes[0] === 0 ? m.demi_parts : 0,
    });
  const tous = m.adultes.map((_, i) => i), ensemble = calcul(tous, enfants, m.union > 0, false);
  const fiscaux = m.union === 2 ? tous.map((i) => calcul([i], i ? [] : enfants, false, true)) : [ensemble];
  const somme = (nom) => 12 * tous.reduce((t, i) => t + +ensemble(nom, i), 0);
  const du = { rentree_scolaire: +ensemble("rentree_scolaire", "foyer") }, h = D.foyers.recours, part = {}, verse = {};
  for (const p of PRESTATIONS_SAUF_RENTREE) du[p] = 12 * ensemble(p, "foyer");
  if (!m.enfants.length && Math.max(...m.adultes.map((a) => a.age)) < D.foyers.age_rsa) du.rsa = 0;
  for (const p in du) {
    part[p] = du[p] <= 0 ? 0 : p === "rsa" ? h.rsa : p === "minimum_vieillesse" ? h.minimum_vieillesse
      : p === "prime_activite" ? Math.min(1, h.prime[m.situation] * (du[p] / 12 / m.unites < 100 ? h.prime.petit : h.prime.grand)) : 1;
    verse[p] = du[p] * part[p];
  }
  return {
    part, verse, impot: fiscaux.reduce((t, c) => t + c("impot_sur_le_revenu", "foyer") + c("impot_sur_le_capital", "foyer"), 0),
    salaries: somme("cotisations_salarie") + somme("csg_crds"), employeurs: somme("cout_du_travail"),
  };
}

function lireFoyers(D) {
  return (D.foyers.lus ||= D.foyers.lignes.map((x) => {
    const v = Object.fromEntries(D.foyers.champs.map((c, i) => [c, x[i]])), n = v.union ? 2 : 1, deux = (nom) => [v[nom + "_1"], v[nom + "_2"]].slice(0, n);
    const [salaires, pensions, ages] = ["salaire", "pension", "age"].map(deux);
    const adultes = ages.map((age, i) => ({ salaire_brut: salaires[i], pension: pensions[i], age, effectif_50: !!v.effectif_50 }));
    const situation = v.union ? (v.enfants.length ? "couple_enfants" : "couple") : v.enfants.length ? "parent_seul" : "seul";
    return { ...v, adultes, autres: deux("autres"), aide_logement: !!v.aide_logement, situation };
  }));
}

// Today's rules applied to everyone, and the fifth of each household by income per unit; adults hosted by others have none. Once.
function avantReforme(D) {
  const F = D.foyers, foyers = lireFoyers(D);
  if (F.avant) return F.avant;
  F.avant = foyers.map((m) => appliquerFoyer(D, m));
  const somme = (v) => v.reduce((t, x) => t + x, 0);
  F.avant.forEach((a, i) => {
    const m = foyers[i], revenus = 12 * somme(m.adultes.map((x) => x.salaire_brut + x.pension)) + somme(m.autres) + m.capital;
    a.niveau = (revenus - a.salaries + somme(Object.values(a.verse)) - a.impot) / m.unites;
  });
  const rang = foyers.map((_, i) => i).filter((i) => !foyers[i].heberge).sort((i, j) => F.avant[i].niveau - F.avant[j].niveau || i - j);
  const total = somme(rang.map((i) => foyers[i].poids)), codes = Object.keys(D.quintiles);
  let cumul = 0;
  for (const i of rang) {
    foyers[i].cinquieme = codes[Math.min(4, Math.floor((5 * (cumul + foyers[i].poids / 2)) / total))];
    cumul += foyers[i].poids;
  }
  return F.avant;
}
// What a change gives one household: euros by item, and [share of such households, euros gained]. Whoever does not claim is not touched.
function ecartFoyer(F, a, b) {
  const e = {};
  for (const p in a.verse) e[p] = b.verse[p] - a.verse[p];
  const aides = Object.values(e).reduce((t, x) => t + x, 0), touchees = Object.keys(e).filter((p) => e[p]);
  e.impot = a.impot - b.impot; e.salaries = a.salaries - b.salaries; e.employeurs = -(b.employeurs - a.employeurs) * F.part_privee;
  const commun = e.impot + e.salaries, part = Math.max(0, ...touchees.map((p) => Math.max(a.part[p], b.part[p])));
  return { e, aides, commun, cas: [[1 - part, commun], ...(part ? [[part, commun + aides / part]] : [])] };
}

// {postes, gagnants, perdants, mesures}. `mesures` are read by reformer() and lireParEcole() like those the page's sliders make.
function chiffrerRegles(D, change) {
  const avant = avantReforme(D), foyers = lireFoyers(D), postes = {}, groupes = {}, heberges = [0, 0], F = D.foyers, gains = [];
  let gagnants = 0, perdants = 0;
  foyers.forEach((m, n) => {
    const g = m.cinquieme && (groupes[m.cinquieme + "|" + m.type] ||= [0, 0, 0]);
    if (g) g[0] += m.poids * m.unites;
    const { e, aides, commun, cas } = ecartFoyer(F, avant[n], appliquerFoyer(D, m, change));
    gains.push(cas);
    for (const k in e) postes[k] = (postes[k] || 0) + (m.poids * e[k]) / 1000;
    const [ou, i] = g ? [g, 1] : [heberges, 0];
    ou[i] += (m.poids * aides) / 1000; ou[i + 1] += (m.poids * commun) / 1000;
    for (const [q, x] of cas) {
      if (x > F.seuil) gagnants += m.poids * q;
      if (x < -F.seuil) perdants += m.poids * q;
    }
  });
  const unites = Object.values(groupes).reduce((t, g) => t + g[0], 0), mesures = [];
  for (const g of Object.values(groupes)) for (const i of [0, 1]) g[i + 1] += (heberges[i] * g[0]) / unites;
  const ajouter = (levier, points, part) => mesures.push({ levier, montant: -points, debut: F.debut, annees: 1, fin: null, part });
  ["prestations", "impot_menages"].forEach((levier, i) => {
    for (const s of [1, -1]) {
      const argent = Object.fromEntries(Object.entries(groupes).map(([k, g]) => [k, Math.max(0, s * g[i + 1])])), total = Object.values(argent).reduce((t, x) => t + x, 0);
      if (total <= 0.5) continue;
      ajouter(levier, (s * 100 * total) / F.pib, Object.keys(D.quintiles).flatMap((q) => Object.keys(D.types).map((t) => {
        const cases = q + "|" + t in groupes ? [q + "|" + t] : Object.keys(groupes).filter((k) => k.startsWith(q + "|"));
        return (1000 * cases.reduce((x, k) => x + argent[k], 0)) / cases.reduce((x, k) => x + groupes[k][0], 0);
      })));
    }
  });
  if (Math.abs(postes.employeurs) > 0.5) ajouter("cotisations_employeurs", (100 * postes.employeurs) / F.pib);
  return { postes, gagnants, perdants, mesures, gains };
}
