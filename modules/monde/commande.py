"""python lancer.py monde [scenario file] [controles]"""

from dataclasses import replace
from pathlib import Path

from modules.dette_publique.scenarios import charger_pack, multiplicateurs
from modules.monde.commerce import RESTE
from modules.monde.controles import controler, effet
from modules.monde.essai import (
    CANAUX,
    DEFAUT,
    Essai,
    changes,
    construire,
    contagions,
    creances,
    emprunts,
    hypotheses,
    lancer,
    lire_essai,
)
from modules.monde.regles_budgetaires import lire
from packs.monde import donnees

SIGNES = {"ok": "passe", "echec": "ÉCHOUE", "absent": "à venir", "partiel": "incomplet"}


def afficher_essai(essai: Essai) -> None:
    central = multiplicateurs()["central"]["valeur"]
    monde, annees, matrice = lancer(essai, multiplicateur=central)
    seul = lancer(essai, liens=False, multiplicateur=central)[0]
    reference = lancer(replace(essai, chocs={}, chocs_taux={}), liens=False, multiplicateur=central)[0]
    en_jeu = changes(essai, annees)
    print(f"{essai.nom}\nHypothèse écrite avant l'essai : {essai.hypothese}\n")
    print(f"Liens : {' ; '.join(CANAUX[c] for c in essai.canaux)}.")
    print(f"Commerce de {matrice.annee}. Part des exportations de chaque pays achetée par les autres, en % :")
    noms = {c: charger_pack(c).NOM for c in essai.pays} | {RESTE: "Reste du monde"}
    for c in essai.pays:
        parts = ", ".join(f"{noms[p]} {100 * x:.0f}" for p, x in matrice.debouches(c).items())
        print(f"  {noms[c]:14} {parts}")
    touchees = sorted(
        (
            {a for choc in essai.chocs.values() for a in choc}
            | {a for e in essai.emprunts.values() for a in e}
            | {a for par_an in essai.cours.values() for a in par_an}
            | {a for par_an in essai.chocs_taux.values() for a in par_an}
        )
        & set(annees)
    )
    periode = f"moyenne {touchees[0]} à {touchees[-1]}"

    def moyenne(serie) -> float:
        """Over the years of the shocks, for a series on the world's calendar."""
        return sum(x for a, x in zip(annees, serie, strict=True) if a in touchees) / len(touchees)

    def pib(resultat, c: str) -> float:
        paires = zip(resultat.rendus[c].detail, reference.rendus[c].detail, strict=True)
        # GDP is in money: prices that left their path are taken off, so that the figure is a volume.
        prix = dict(zip(annees, resultat.recus[c].prix or (0.0,) * len(annees), strict=True))
        return sum(100 * (a.pib / b.pib / (1 + prix.get(a.annee, 0.0)) - 1) for a, b in paires if a.annee in touchees) / len(
            touchees
        )

    print(f"\nÉcart au fil de l'eau, {periode} : PIB en %, exportations en %, taux d'emprunt en point")
    print(f"{'':14}{'PIB seul':>10}{'PIB relié':>11}{'exportations':>14}{'taux':>8}")
    for c in essai.pays:
        recu = monde.recus[c]
        # The rate a union adds, and what the long rate alone catches from another country.
        vendu, taux = (
            100 * moyenne(recu.exportations),
            100 * (moyenne(recu.taux) + (moyenne(recu.taux_long) if recu.taux_long else 0.0)),
        )
        print(f"{noms[c]:14}{pib(seul, c):10.3f}{pib(monde, c):11.3f}{vendu:14.3f}{taux:8.3f}")
    if sources := contagions(essai, annees):
        k = hypotheses()["contagion_taux_longs"]
        qui = ", ".join(noms[s.source] for s in sources)
        print(f"\nTaux longs : {k[essai.cas]} point ailleurs par point de hausse des taux de {qui}. {k['source']}.")
        print("La colonne taux est ce que les autres ajoutent au taux long de chacun ; la hausse propre d'un pays n'y est pas.")
    if "frein" in essai.canaux:
        f = hypotheses()["frein_taux_activite"]
        print(
            f"\nFrein des taux : un point de taux long ôte {f['long'][0]} % de PIB la première année et {f['long'][-1]} % la quatrième,"
        )
        print(f"un point de taux court {f['court'][0]} % et {f['court'][-1]} %. {f['source']}.")
        print(
            f"PIB de {annees[-1]}, écart au fil de l'eau en % : "
            + ", ".join(f"{noms[c]} {100 * (monde.rendus[c].activite[-1]):.3f}" for c in essai.pays)
        )
    if en_jeu:
        afficher_changes(essai, en_jeu, monde, annees, matrice, noms, moyenne, periode)
    communs = emprunts(essai, construire(essai, central)[0], annees)
    part = {c: 100 * sum(e.part(c)[-1] for e in communs if c in e.pib) for c in essai.pays}
    print(f"\nDette publique en {annees[-1]}, en % du PIB" + (", et part de la dette commune" if communs else ""))
    print(f"{'':14}{'seul':>9}{'relié':>9}{'écart':>9}" + (f"{'commune':>9}{'total':>9}" if communs else ""))
    for c in essai.pays:
        avant, apres = (100 * r.rendus[c].detail[-1].ratio for r in (seul, monde))
        suite = f"{part[c]:9.2f}{apres + part[c]:9.2f}" if communs else ""
        print(f"{noms[c]:14}{avant:9.2f}{apres:9.2f}{apres - avant:9.2f}{suite}")
    for e in communs:
        print(
            f"L'union emprunte à {100 * e.taux[0]:.2f} % la première année : la moyenne de ses membres connus, pesés par leur PIB."
        )
    afficher_regles(essai, reference, monde, noms)
    afficher_creances(essai, reference, monde, noms)
    print(f"\nLes pays s'accordent en {monde.tours} tours, sur {annees[0]} à {annees[-1]}.")
    if r := essai.reference:
        print(f"\nPIB, {noms[r.pays]}, en %, selon l'effet de la dépense sur l'activité et la réaction des importations")
        print(f"{'':14}" + "".join(f"{x:>12}" for x in ("basse", "de l'étude", "haute")))
        for m in multiplicateurs().values():
            print(
                f"{m['nom']:14}"
                + "".join(f"{effet(replace(essai, cas=cas), m['valeur']):12.3f}" for cas in ("bas", "valeur", "haut"))
            )
        print(f"Repère publié : {r.repere} %, au plus {r.haut} %. {r.source}")
        print(f"Réaction des importations : {hypotheses()['elasticite_importations']['source']}")
    if en_jeu:
        if "taux_change" in essai.canaux:
            print("\nSeule la hausse de taux écrite dans le scénario fait bouger une monnaie : ni le taux commun d'une union,")
            suite = (
                "Maquette, pas un chiffrage."
                if "frein" in essai.canaux
                else "Ni effet des taux sur l'activité. Maquette, pas un chiffrage."
            )
            print(f"ni les échanges, ni les capitaux ne le font. {suite}")
        else:
            print("\nLes monnaies bougent parce que le scénario le dit : rien ici ne dit pourquoi, ni ce qu'en font les taux.")
            print("Ni effet des taux sur l'activité, ni mouvement de capitaux. Maquette, pas un chiffrage.")
    else:
        print("\nNi prix, ni taux de change, ni effet des taux sur l'activité. Maquette, pas un chiffrage.")


def afficher_changes(essai: Essai, en_jeu, monde, annees, matrice, noms: dict[str, str], moyenne, periode: str) -> None:
    """What the currencies that move do to each country's trade and prices, then to what its residents hold abroad."""
    h = hypotheses()
    bouge = ", ".join(f"{m} {100 * max(serie, key=abs):+.1f} % au plus" for m, serie in en_jeu.cours.items())
    print(f"\nMonnaies qui bougent contre celles qui ne bougent pas : {bouge}")
    print(f"{periode}, en % : la monnaie contre celles des partenaires, puis ce que les prix font aux échanges")
    print(f"{'':14}{'monnaie':>9}{'ventes':>9}{'achats':>9}{'solde, % PIB':>14}{'prix conso':>12}")
    pays = construire(essai, 0.0)[0]
    for c in essai.pays:
        serie = range(len(annees))
        effectif, vendu, achete = (
            100 * moyenne(tuple(f(c, matrice, i) for i in serie))
            for f in (en_jeu.effectif, en_jeu.exportations, en_jeu.importations)
        )
        solde = pays[c].ouverture * vendu - pays[c].importations * achete
        print(f"{noms[c]:14}{effectif:9.2f}{vendu:9.2f}{achete:9.2f}{solde:14.2f}{100 * moyenne(monde.recus[c].prix):12.3f}")
    e, r = h["elasticite_commerce_change"], h["repercussion_change_prix"]
    print(f"Échanges : {e[essai.cas]} % de volume par % de change. {e['source']}.")
    print("La même étude trouve en moyenne 1,5 % du PIB de solde extérieur pour 10 % de change, sur tout le commerce d'un pays.")
    print(f"Prix : {r[essai.cas]} % par % de change. {r['source']}.")
    print("Le commerce entre pays d'une même monnaie ne bouge pas ; le reste du monde est en euros pour sa part connue.")
    if "taux_change" in essai.canaux:
        t = h["reaction_change_taux"]
        print(f"Monnaie : {t[essai.cas]} % par point de taux de plus que les autres. {t['source']}.")
    c = creances(essai)
    fin = annees[-1]
    cours = {p: en_jeu.cours.get(en_jeu.monnaies[p], (0.0,))[-1] for p in essai.pays}
    print(
        f"\nCe que les titres publics détenus à l'étranger gagnent en valeur avec les monnaies de {fin}, en % du PIB du détenteur"
    )
    print(f"{'détenteur':14}" + "".join(f"{noms[x][:12]:>13}" for x in essai.pays) + f"{'ensemble':>13}")
    for d in (d for d in essai.pays if d in c.parts):
        gains = {x: 100 * c.reevaluation(d, x, cours[d], cours[x]) for x in essai.pays if x in c.parts[d]}
        cases = "".join(f"{gains[x] + 0.0:13.3f}" if x in gains else f"{'':13}" for x in essai.pays)
        print(f"{noms[d]:14}{cases}{sum(gains.values()) + 0.0:13.3f}")
    print(
        f"Titres de fin {c.annee}, comme si chaque dette était toute dans la monnaie de son émetteur. Une lecture, pas un lien :"
    )
    print("ce gain ou cette perte ne change ici ni la dépense des détenteurs ni les taux.")


def afficher_regles(essai: Essai, reference, monde, noms: dict[str, str]) -> None:
    """Each member's own debt and deficit against its union's reference values, without the shocks and with them."""
    for u in essai.unions:
        fiche = donnees.unions()[u]
        if not (regles := donnees.regles(u)):
            continue
        print(
            f"\nRègles de {fiche['nom']} : déficit sous {100 * regles.deficit_max:.0f} % du PIB, dette en baisse au-delà de 60 %"
        )
        print(f"{'':14}{'':14}{'années en déficit':>19}{'dette, pts/an':>15}{'demandé':>9}")
        for c in (m for m in fiche["membres"] if m in essai.pays):
            for nom, resultat in (("fil de l'eau", reference), ("scénario", monde)):
                d = resultat.rendus[c].detail
                x = lire(regles, tuple(a.annee for a in d), tuple(a.deficit for a in d), tuple(a.ratio for a in d))
                trop = f"{len(x.annees_en_deficit)} sur {len(d)}"
                demande = f"{-100 * x.baisse_demandee:+9.2f}" if x.baisse_demandee else f"{'aucune':>9}"
                print(f"{noms[c]:14}{nom:14}{trop:>19}{-100 * x.baisse:+15.2f}{demande}")
        print(f"Dette propre de chaque pays, dette commune exclue. {fiche['regles']['source']}.")
        print("Seules les valeurs de référence sont lues : ni trajectoire de dépenses nettes, ni solde corrigé du cycle.")


def afficher_creances(essai: Essai, reference, monde, noms: dict[str, str]) -> None:
    """Who holds whose public debt, and the interest that moves between countries with the scenario."""
    c = creances(essai)
    declarants = [d for d in essai.pays if d in c.parts]
    tete = f"{'détenteur':14}" + "".join(f"{noms[e][:12]:>13}" for e in essai.pays)

    def tableau(valeur, chiffres: int = 2) -> None:
        print(tete)
        for d in declarants:
            cases = (f"{100 * valeur(d, e) + 0.0:13.{chiffres}f}" if e in c.parts[d] else f"{'':13}" for e in essai.pays)
            print(f"{noms[d]:14}" + "".join(cases))

    print(f"\nQui détient la dette publique de qui, fin {c.annee} : titres, en % de la dette de l'émetteur (en colonne)")
    tableau(lambda d, e: c.parts[d][e])
    if muets := [noms[p] for p in essai.pays if p not in c.parts]:
        print(f"Sans ligne : {', '.join(muets)}, qui ne disent pas au FMI qui a émis les titres que leurs résidents détiennent.")
    print("Ce que chaque détenteur y a placé, en % de son propre PIB")
    tableau(c.exposition)

    def verse(resultat, e: str) -> tuple[float, ...]:
        return tuple(a.interets / a.pib for a in resultat.rendus[e].detail)

    surcroit = {e: tuple(a - b for a, b in zip(verse(monde, e), verse(reference, e), strict=True)) for e in essai.pays}
    fin = monde.rendus[essai.pays[0]].detail[-1].annee
    print(f"Intérêts reçus en plus en {fin} avec le scénario, en % du PIB du détenteur")
    tableau(lambda d, e: round(c.recu(d, e, surcroit[e])[-1], 6), 4)
    print("Chaque détenteur garde sa part de la dette et touche son taux moyen ; tailles des pays figées à cette année-là.")
    print("FMI, enquête CPIS, lue sur DBnomics. Valeur de marché des titres, rapportée à une dette en valeur nominale.")


def lancer_monde(options: list[str]) -> int:
    fichiers = [o for o in options if o != "controles"]
    if len(fichiers) > 1:
        print(__doc__)
        return 2
    essai = lire_essai(Path(fichiers[0]) if fichiers else DEFAUT)
    if "controles" not in options:
        afficher_essai(essai)
        return 0
    controles = controler(essai, multiplicateurs()["central"]["valeur"])
    for c in controles:
        juge = {"source": "compare des chiffres publiés entre eux", "calcul": "juge le calcul"}[c.origine]
        print(f"\n[{SIGNES[c.etat]}] {c.nom} ({juge})")
        for x in c.lignes:
            print(
                f"  {SIGNES[x.etat]:>8}  {x.objet} : attendu {x.attendu}, obtenu {x.obtenu}" + (f". {x.note}" if x.note else "")
            )
    passes = sum(c.etat == "ok" for c in controles)
    print(f"\n{passes} contrôles sur {len(controles)} passent")
    return 0
