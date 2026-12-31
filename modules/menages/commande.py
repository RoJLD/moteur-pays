"""`python lancer.py menages`: who gains and who loses, among forty kinds of households.

python lancer.py menages                                          # incomes, taxes and benefits today
python lancer.py menages tva=-0.5 prestations:modestes=0.5        # points of GDP; negative brings money in
python lancer.py menages impot_menages:aises=-1 cotisations_employeurs=1
python lancer.py menages controles

After the colon, who gets or pays the amount: actuelle (as today, by default), uniforme, modestes, aises, revenu,
retraites, patrimoine.
"""

from modules.branches.nombres import nombre
from modules.circuit.calage import lire_comportements
from modules.circuit.modele import MESURES, nommer, simuler
from modules.menages.controles import controler
from modules.menages.effets import AU_CHOIX, CLES, Effet, Part, apres_reactions, au_depart, economie, perdants, resumer, total
from modules.menages.population import Population, construire
from packs.menages import PAYS, QUINTILES, TYPES

ANNEE = 5


def _signe(x: float, decimales: int = 0) -> str:
    texte = nombre(x, decimales)
    return texte if texte.startswith("−") or round(x, decimales) == 0 else f"+{texte}"


def afficher_population(pop: Population) -> None:
    print(f"Ménages, {pop.annee}, euros par an et par unité de consommation\n")
    print(f"{'':42}{'Salaires':>10}{'Prestations':>13}{'Impôts':>9}{'Cotisations':>13}{'Disponible':>12}{'Dont TVA':>10}")
    for champ, noms in (("quintile", QUINTILES), ("type", TYPES)):
        for k, nom in noms.items():
            groupes = [g for g in pop.groupes if getattr(g, champ) == k]
            unites = sum(g.unites for g in groupes)
            valeurs = [sum(g.montants[p] for g in groupes) for p in ("D1", "D62", "D5", "D61")]
            valeurs += [sum(g.revenu for g in groupes), sum(g.tva for g in groupes)]
            largeurs = (10, 13, 9, 13, 12, 10)
            print(f"{nom:42}" + "".join(f"{nombre(1e6 * v / unites):>{n}}" for v, n in zip(valeurs, largeurs, strict=True)))
        print()
    print("Salaires avec cotisations des employeurs, retraites dans les prestations, loyers imputés dans le revenu")


def decrire(p: Part) -> str:
    if isinstance(p.cle, tuple):
        return ", réparti selon le revenu et la famille des foyers touchés"
    return f", {CLES[p.cle]}" if p.mesure in AU_CHOIX else ""


def afficher_effets(depart: list[Effet], apres: list[Effet], annees: int = ANNEE) -> None:
    print(f"\n{'':42}{'Le premier jour':^22}{f'Après {annees} ans':^22}")
    print(f"{'':42}" + f"{'€ par an':>11}{'% du revenu':>13}" * 2)
    for champ, noms in (("quintile", QUINTILES), ("type", TYPES)):
        colonnes = [resumer(x, champ) for x in (depart, apres)]
        for k, nom in noms.items():
            print(f"{nom:42}" + "".join(f"{_signe(c[k][0]):>11}{_signe(c[k][1], 1):>13}" for c in colonnes))
        print()
    for nom, effets in (("Le premier jour", depart), (f"Après {annees} ans", apres)):
        gagne, perd = perdants(effets)
        print(f"{nom} : {nombre(gagne)} % des ménages sont dans un groupe qui gagne, {nombre(perd)} % dans un groupe qui perd")
    ordre = sorted(apres, key=lambda e: e.argent / e.groupe.revenu)
    for titre, extremes in (("Perdent le plus", ordre[:3]), ("Gagnent le plus", ordre[:-4:-1])):
        print(f"\n{titre}, après {annees} ans")
        for e in extremes:
            part = 100 * e.argent / e.groupe.revenu
            print(f"  {_signe(part, 1):>6} %  {TYPES[e.groupe.type]}, {QUINTILES[e.groupe.quintile].lower()}")

    if not any(e.argent for e in depart):
        print("\nLe premier jour, la mesure ne passe pas par les revenus des ménages : elle leur arrive par l'emploi et les prix")
    if any(e.services for e in depart):
        print("\nServices publics en plus ou en moins, non comptés ci-dessus, euros par an")
        for k, (euros, _) in resumer(depart, "quintile", "services").items():
            print(f"  {QUINTILES[k]:40}{_signe(euros):>8}")
    print(
        "\nPouvoir d'achat par unité de consommation. Moyennes de groupes : dans chacun, des ménages gagnent et d'autres perdent"
    )
    print("Après réactions, les salaires et les prestations ont suivi les prix : sans cela, les gains seraient plus faibles")


def lancer_menages(options: list[str]) -> int:
    code, parts, vues = "fr", [], []
    for o in options:
        gauche, _, valeur = o.partition("=")
        nom, _, cle = gauche.partition(":")
        if o in PAYS:
            code = o
        elif nom in MESURES:
            try:
                parts.append(Part(nom, float(valeur.replace(",", ".")) if valeur else 1.0, cle or "actuelle"))
            except ValueError as e:
                print(e)
                return 2
        elif o == "controles":
            vues.append(o)
        else:
            print(f"Inconnu : {o}. Mesures : {', '.join(MESURES)}. Parts : {', '.join(CLES)}. Pays : {', '.join(PAYS)}")
            return 2
    if vues:
        from lancer import afficher_controles

        controles = controler(code)
        afficher_controles(controles)
        return 1 if any(x.etat == "echec" for x in controles) else 0
    pop = construire(code)
    if not parts:
        afficher_population(pop)
        return 0
    eco = economie(pop)
    etat = simuler(eco, lire_comportements(), {p.circuit: (total(parts, p.circuit),) for p in parts}, ANNEE)[-1]
    for p in parts:
        cout = "coûte" if p.montant >= 0 else "rapporte"
        print(f"{nommer(p.mesure, p.montant)} : {cout} {nombre(abs(p.montant), 2)} point de PIB avant toute réaction{decrire(p)}")
    afficher_effets(au_depart(pop, parts), apres_reactions(pop, eco, etat, parts))
    return 0
