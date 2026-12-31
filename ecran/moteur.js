// The debt model of modules/dette_publique/dynamique.py, for the browser. tests/test_ecran.py keeps the two identical.
function projeter(d, t, x = {}) {
  const { debut = 0, taux = 0, croissance = 0, debut_effort = 0, effort = 0, annees = 0, multiplicateur = 0,
    solde_an = [], activite_an = [], croissance_an = [], prix_an = [], taux_an = [], taux_long_an = [], emprunts_an = [],
    reaction_taux = 0, part_indexee = 0, repercussion_prix = 1 } = x;
  const an = (serie, i) => (serie.length ? serie[i] : 0);
  const ratioDepart = d.dette / d.pib;
  const coupons0 = () => {
    const moyenne = (d.dette + d.dette_precedente) / 2;
    return ((d.interets - d.indexation - d.taux_court * d.part_courte * moyenne) / moyenne) * d.dette;
  };
  const couponsFin = (dette, coupons, long, hausse) =>
    coupons * (1 - d.part_refinancee) + long * (1 - d.part_courte) * (d.part_refinancee * dette + hausse);
  const placement = (i) => (t.placements && t.placements.length ? t.placements[i] : 0);
  const indexation = (i) => (t.indexation && t.indexation.length ? t.indexation[i] : 0);
  const interets = (dette, coupons, long, court) => [
    court * d.part_courte * dette + (coupons + couponsFin(dette, coupons, long, 0)) / 2,
    (court * d.part_courte + long * (1 - d.part_courte)) / 2,
  ];

  // Primary balances that give the targeted deficits when nothing is changed, then held constant.
  const primaires = [];
  let dette = d.dette, coupons = coupons0(), pib = d.pib;
  t.annees.forEach((_, i) => {
    pib *= 1 + t.croissance[i];
    const vise = t.deficit_vise[i];
    if (vise === null) return primaires.push(primaires[i - 1]);
    const [fixe, parEuro] = interets(dette, coupons, t.taux_long[i], t.taux_court[i]);
    const hausse = (vise + placement(i)) * pib;
    primaires.push((fixe + indexation(i) * dette + parEuro * hausse) / pib - vise);
    coupons = couponsFin(dette, coupons, t.taux_long[i], hausse);
    dette += hausse;
  });

  dette = d.dette; coupons = coupons0(); pib = d.pib;
  let reference = d.pib;
  return t.annees.map((annee, i) => {
    const touche = annee >= debut;
    const prix = an(prix_an, i);
    const choc = (touche ? taux : 0) + an(taux_an, i) + repercussion_prix * prix;
    const prime = reaction_taux * (dette / pib - ratioDepart);
    const cumul = effort * Math.min(Math.max(annee - debut_effort + 1, 0), annees);
    reference *= (1 + t.croissance[i] + (touche ? croissance : 0) + an(croissance_an, i)) * (1 + prix);
    pib = reference * (1 - multiplicateur * cumul + an(activite_an, i));
    const primaire = (primaires[i] + cumul + an(solde_an, i)) * reference - d.recettes * (reference - pib);
    const long = t.taux_long[i] + choc + prime + an(taux_long_an, i);
    const [base, parEuro] = interets(dette, coupons, long, t.taux_court[i] + choc);
    const fixe = base + (indexation(i) + part_indexee * prix) * dette;
    const hausse = (fixe - primaire + (placement(i) + an(emprunts_an, i)) * reference) / (1 - parEuro);
    const charge = fixe + parEuro * hausse;
    coupons = couponsFin(dette, coupons, long, hausse);
    const taux_moyen = charge / dette;
    dette += hausse;
    return { annee, pib, dette, interets: charge, ratio: dette / pib, deficit: (charge - primaire) / pib, taux_moyen };
  });
}
