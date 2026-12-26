// Poverty, departments, branches and worlds until 2070. tests/test_analyses.py keeps them identical to modules/foyers/niveaux.py,
// modules/territoires, modules/equilibre and modules/prospective.
const entre = (points, x) => {
  let i = 0;
  while (i < points.length - 2 && points[i + 1][0] <= x) i++;
  const [[a, u], [b, v]] = [points[i], points[i + 1]];
  return u + ((v - u) * (x - a)) / (b - a);
};
// Standard of living at rank `u` among one kind of family.
function niveauAuRang(c, u) {
  const f = c.forme, [bas, seuil] = c.points[0], [milieu, mediane] = c.points.at(-1), [haut, dernier] = f.points.at(-1);
  if (u < bas) return seuil * (u / bas) ** f.puissance;
  if (u <= milieu) return entre(c.points, u);
  const tous = u <= haut ? entre(f.points, u) : dernier * ((1 - haut) / (1 - u)) ** (1 / f.alpha);
  return mediane * (tous / c.mediane) ** c.etirement;
}

// Each household but the hosted ones: {i, type, personnes, niveau}, from the poorest to the best off. Once.
function placesDe(D) {
  const N = D.niveaux;
  if (N.places) return N.places;
  const avant = avantReforme(D), foyers = lireFoyers(D), groupes = {}, sortie = [];
  foyers.forEach((m, i) => { if (!m.heberge) (groupes[N.types[m.type]] ||= []).push([avant[i].niveau, i, m.poids * (m.adultes.length + m.enfants.length)]); });
  for (const [type, l] of Object.entries(groupes)) {
    const total = l.reduce((t, x) => t + x[2], 0);
    let cumul = 0;
    for (const [, i, n] of l.sort((a, b) => a[0] - b[0] || a[1] - b[1])) {
      sortie.push({ i, type, personnes: (n * N.personnes[type]) / total, niveau: N.hausse * niveauAuRang(N.courbes[type], (cumul + n / 2) / total) });
      cumul += n;
    }
  }
  return (N.places = sortie.sort((a, b) => a.niveau - b.niveau));
}
const partSous = (l, seuil) => {
  let sous = 0, tous = 0;
  for (const x of l) { tous += x.personnes; if (x.niveau < seuil) sous += x.personnes; }
  return tous ? (100 * sous) / tous : 0;
};
function mesurerNiveaux(D, liste) {
  const l = [...liste].sort((a, b) => a.niveau - b.niveau), total = l.reduce((t, x) => t + x.personnes, 0), revenu = l.reduce((t, x) => t + x.personnes * x.niveau, 0);
  let reste = total / 2, k = 0, cumul = 0, aire = 0;
  while (k < l.length - 1 && (reste -= l[k].personnes) > 0) k++;
  for (const x of l) {
    const part = (x.personnes * x.niveau) / revenu;
    aire += (x.personnes / total) * (cumul + part / 2);
    cumul += part;
  }
  const mediane = l[k].niveau, seuil = D.niveaux.pauvre * mediane, pauvrete = partSous(l, seuil);
  const par_type = Object.fromEntries(Object.keys(D.niveaux.personnes).map((t) => [t, partSous(l.filter((x) => x.type === t), seuil)]));
  return { mediane, pauvrete, pauvres: (pauvrete * total) / 100, gini: 1 - 2 * aire, par_type };
}
// `gains`: for each household of the sample, [[share, euros a year]], as chiffrerRegles() returns them.
function changerNiveaux(D, gains) {
  const foyers = lireFoyers(D), base = placesDe(D), avant = (D.niveaux.avant ||= mesurerNiveaux(D, base)), somme = (g) => g.reduce((t, [p, x]) => t + p * x, 0);
  let heberges = 0, ailleurs = 0, tout = 0, unites = 0;
  foyers.forEach((m, i) => {
    const brut = m.poids * gains[i].reduce((t, [p, x]) => t + p * Math.abs(x), 0);
    tout += brut;
    if (m.heberge) { heberges += m.poids * somme(gains[i]); ailleurs += brut; } else unites += m.poids * m.unites;
  });
  const chez_tous = heberges / unites, apres = [], dixiemes = Array.from({ length: 10 }, () => [0, 0]), total = base.reduce((t, x) => t + x.personnes, 0);
  let cumul = 0;
  for (const x of base) {
    const u = foyers[x.i].unites, d = dixiemes[Math.min(9, Math.floor((10 * (cumul + x.personnes / 2)) / total))];
    for (const [p, g] of gains[x.i]) if (p > 0) apres.push({ type: x.type, personnes: x.personnes * p, niveau: x.niveau + g / u + chez_tous });
    d[0] += x.personnes; d[1] += x.personnes * (somme(gains[x.i]) / u + chez_tous);
    cumul += x.personnes;
  }
  return {
    avant, apres: mesurerNiveaux(D, apres), seuil_fixe: partSous(apres, D.niveaux.pauvre * avant.mediane),
    par_dixieme: dixiemes.map(([n, g]) => g / n), ailleurs: tout ? ailleurs / tout : 0,
  };
}

// What is left of each measure in the last year: [{mesure, part, montant}], amounts positive when they cost the public purse.
const enPlein = (D, mesures) => marchesDe(D, mesures).filter((m) => m.an < D.trajectoire.annees.length);
// Millions a year won or lost by households of each department, before anyone reacts.
function argentParDepartement(D, mesures) {
  const T = D.territoires, sortie = T.lignes.map(() => 0);
  for (const m of enPlein(D, mesures)) {
    const parts = T.argent[m.mesure];
    if (!parts) continue;
    let un = parts[m.part] || parts.actuelle;
    if (Array.isArray(m.part)) {
      const q = Object.keys(D.quintiles), argent = partager(D, m.part), recu = q.map(() => 0), unites = q.map(() => 0);
      D.groupes.forEach((g, i) => { const k = q.indexOf(g[0]); recu[k] += argent[i]; unites[k] += g[3]; });
      const poids = T.cinquiemes.map((c) => c.reduce((t, n, k) => t + (n * recu[k]) / unites[k], 0));
      const total = poids.reduce((a, b) => a + b, 0), point = parts.actuelle.reduce((a, b) => a + b, 0);
      un = poids.map((p) => (point * p) / total);
    }
    un.forEach((x, i) => (sortie[i] += m.montant * x));
  }
  return sortie;
}
// What households pay on what they burn themselves; `rendu`: the same amount given back to each inhabitant.
function carboneParDepartement(D, prix, rendu) {
  const T = D.territoires, paye = T.carbone.map((x) => x * prix), n = T.lignes.reduce((t, l) => t + l[2], 0), total = paye.reduce((a, b) => a + b, 0);
  return rendu ? paye.map((x, i) => x - (total * T.lignes[i][2]) / n) : paye;
}
// {production, emplois, prix, departements}, in %, and pib: the curve drawn through five solutions. Null when nothing more is bought.
function achatsPublics(D, mesures) {
  const s = { fonctionnement: 0, investissement: 0 };
  for (const m of enPlein(D, mesures)) if (m.mesure in s) s[m.mesure] += m.montant;
  const { fonctionnement: x, investissement: y } = s, A = D.territoires.achats;
  if (Math.abs(x) + Math.abs(y) < 1e-9) return null;
  const lire = (a, b, c, d, e) => ((a - b) / 2) * x + ((a + b) / 2) * x * x + ((c - d) / 2) * y + ((c + d) / 2) * y * y + (e - a - c) * x * y;
  const liste = (k) => A[0][k].map((_, i) => lire(...A.map((q) => q[k][i])));
  return { production: liste("production"), emplois: liste("emplois"), prix: liste("prix"), departements: liste("departements"), pib: lire(...A.map((q) => q.pib)) };
}
// Departments added up by region, or all of them as they are: {nom, personnes, argent, revenu, emplois, emplois_depart}.
function lieux(D, argent, emplois, parRegion) {
  const g = new Map();
  D.territoires.lignes.forEach(([nom, region, personnes, revenu, n], i) => {
    const cle = parRegion ? region : nom, x = g.get(cle) || { nom: cle, personnes: 0, argent: 0, revenu: 0, emplois: 0, emplois_depart: 0 };
    x.personnes += personnes; x.argent += argent[i]; x.revenu += revenu; x.emplois += emplois ? (n * emplois[i]) / 100 : 0; x.emplois_depart += n;
    g.set(cle, x);
  });
  return [...g.values()];
}

// Each world with the reform: its debt in 2070, and what must be found every year for that debt to be today's. `dette`: points of debt
// the reform adds in 2070, as parNaissance() finds them; they hardly change from one world to another.
const dansChaqueMonde = (D, dette) => D.mondes.map((m) => ({ ...m, dette_avec: m.dette + dette, effort_avec: m.effort + dette / m.pente }));
