// The plans of modules/plans/plan.py, for the browser. tests/test_plans.py keeps the two identical.
const interpoler = (annees, valeurs, n) => {
  if (n <= annees[0]) return valeurs[0];
  for (let i = 1; i < annees.length; i++)
    if (n <= annees[i]) return valeurs[i - 1] + ((valeurs[i] - valeurs[i - 1]) * (n - annees[i - 1])) / (annees[i] - annees[i - 1]);
  return valeurs.at(-1);
};

// `vieux`: spending added by ageing, share of GDP, one value per year. `monde`: series as shares, one value per year.
function reglagesDuPlan(mesures, ecole, monde, vieux, annees, recettes) {
  const solde = annees.map(() => 0), activite = annees.map(() => 0);
  for (const m of mesures) {
    const marches = Array.from({ length: m.annees }, (_, i) => [m.debut + i, m.montant / m.annees]);
    if (m.fin != null) marches.push([m.fin + 1, -m.montant]);
    for (const [debut, pas] of marches)
      annees.forEach((annee, i) => {
        const n = annee - debut + 1;
        if (n < 1) return;
        if (m.levier === "age") {
          const pib = interpoler(ecole.age.annees, ecole.age.pib, n);
          solde[i] += (pas * (interpoler(ecole.age.annees, ecole.age.solde, n) - recettes * pib)) / 100;
          activite[i] += (pas * pib) / 100;
        } else {
          const p = ecole.leviers[m.levier];
          solde[i] += pas / 100;
          activite[i] -= (pas * interpoler(p.annees, p.valeurs, n)) / 100;
        }
      });
  }
  return {
    solde_an: solde.map((x, i) => x - vieux[i]),
    activite_an: activite.map((x, i) => x + monde.activite_an[i]),
    croissance_an: monde.croissance_an, prix_an: monde.prix_an, taux_an: monde.taux_an, emprunts_an: monde.emprunts_an,
    reaction_taux: ecole.reaction_taux / 100, part_indexee: monde.part_indexee, repercussion_prix: monde.repercussion_prix,
  };
}

// modules/plans/branches.py: gaps with the same year without the plan, in %, for emissions and for the income of industry.
function empreinteDuPlan(mesures, ecole, poids, annees) {
  const emissions = annees.map(() => 0), industrie = annees.map(() => 0);
  for (const m of mesures) {
    const marches = Array.from({ length: m.annees }, (_, i) => [m.debut + i, m.montant / m.annees]);
    if (m.fin != null) marches.push([m.fin + 1, -m.montant]);
    for (const [debut, pas] of marches)
      annees.forEach((annee, i) => {
        const n = annee - debut + 1;
        if (n < 1) return;
        const p = ecole.leviers[m.levier], e = ecole.emissions;
        const pib = pas * (m.levier === "age" ? interpoler(ecole.age.annees, ecole.age.pib, n) : -interpoler(p.annees, p.valeurs, n));
        emissions[i] += pib * poids[m.levier].emissions - (m.levier === "taxe_carbone" ? pas * interpoler(e.annees, e.valeurs, n) : 0);
        industrie[i] += pib * poids[m.levier].industrie;
      });
  }
  return { emissions, industrie };
}
