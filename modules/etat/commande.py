"""What running a State takes: its staff, its buildings, its IT projects and its office tools.

python lancer.py etat                                  # everything, for France
python lancer.py etat personnel                        # posts and average cost, ministry by ministry
python lancer.py etat recruter 1000 9 ministere=Justice sorties=200 mois_sorties=7   # what 1,000 hires in September cost
python lancer.py etat immobilier                       # buildings and their condition
python lancer.py etat bureaux 25000 1000 cout=300 travaux=500 prix=2000 vendu=0.5    # 25,000 m² for 1,000 people
python lancer.py etat projets                          # how cost and duration of big IT projects moved
python lancer.py etat avis projet 12 jour=2026-12-28   # must this project, 12 million, first be shown? (projet, logiciel)
python lancer.py etat outils                           # office tools to take as they are
Add pays=<code> for another country, once its pack has an `etat` folder.
"""

from datetime import UTC, date, datetime

from modules.etat import immobilier, numerique
from modules.etat.lecture import fiche, hypothese, lots, ministeres, regles, releves
from modules.etat.personnel import Mouvement, effet, mois_moyen


def nombre(x: float, decimales: int = 0) -> str:
    return f"{x:,.{decimales}f}".replace(",", " ").replace(".", ",")


def afficher_personnel(pays: str) -> None:
    tous, e = ministeres(pays), fiche(pays)["emplois"]
    debut, fin = min(tous[0].emplois), max(tous[0].emplois)
    print(f"Emplois en équivalent temps plein, et coût moyen d'un emploi en {e['annee_du_cout']}, retraite comprise")
    print(f"{'':36}{debut:>12}{fin:>12}{'écart':>10}{'coût moyen':>14}")
    for m in tous:
        a, b = m.emplois[debut], m.emplois[fin]
        print(f"{m.nom:36}{nombre(a):>12}{nombre(b):>12}{nombre(b - a):>10}{nombre(m.cout):>12} {fiche(pays)['devise']}")
    a, b = (sum(m.emplois[x] for m in tous) for x in (debut, fin))
    print(f"{'Ensemble de ces ministères':36}{nombre(a):>12}{nombre(b):>12}{nombre(b - a):>10}")
    s = e["schema"]
    print(
        f"\n{nombre(s['postes'])} postes créés en {s['annee']} n'en pèsent que {nombre(s['effet'])} cette année-là : les arrivées se font "
        f"en moyenne au mois {nombre(mois_moyen(s['postes'], s['effet']), 1)}, et {nombre(s['postes'] - s['effet'])} pèseront l'année suivante"
    )
    print(f"Source : {e['source']}")


def afficher_recrutement(pays: str, entrees: float, mois: int, sorties: float, mois_sorties: int, nom: str | None) -> None:
    tous, annee = ministeres(pays), fiche(pays)["emplois"]["annee_du_cout"]
    if nom:
        trouves = [m for m in tous if nom.casefold() in m.nom.casefold()]
        if len(trouves) != 1:
            choix = ", ".join(m.nom for m in trouves or tous)
            raise ValueError(f"{'Plusieurs ministères portent' if trouves else 'Aucun ministère ne porte'} ce nom : {choix}")
        qui, cout = trouves[0].nom, trouves[0].cout
    else:
        poids = sum(m.emplois[annee] for m in tous)
        qui, cout = "Ensemble des ministères", sum(m.cout * m.emplois[annee] for m in tous) / poids
    e = effet([Mouvement(mois, entrees=entrees), Mouvement(mois_sorties, sorties=sorties)], cout)
    devise = fiche(pays)["devise"]
    print(f"{qui} : {nombre(entrees)} arrivées au mois {mois}, {nombre(sorties)} départs au mois {mois_sorties}")
    print(f"  Postes en plus à la fin de l'année      {nombre(e.postes):>10}")
    print(f"  Emplois comptés cette année             {nombre(e.emplois):>10}")
    print(f"  Emplois reportés sur l'année suivante   {nombre(e.report):>10}")
    print(f"  Coût cette année                        {nombre(e.cout, 1):>10} M{devise}")
    print(f"  Coût en année pleine                    {nombre(e.cout + e.cout_reporte, 1):>10} M{devise}")
    print(f"Au coût moyen de {annee}, {nombre(cout)} {devise} par an. Un débutant coûte moins : c'est donc plutôt un maximum")


def afficher_immobilier(pays: str) -> None:
    x = fiche(pays)["immobilier"]
    batis = [lot for lot in lots(pays) if lot.type in x["batiments"]]

    def ligne(nom: str, b: immobilier.Bilan) -> str:
        reprendre = f"{nombre(100 * b.a_reprendre)} %" if b.connu else "inconnu"
        return (
            f"{nom[:44]:45}{nombre(b.biens):>9}{nombre(b.surface / 1e6, 2):>10}{nombre(100 * b.possede):>9} %"
            f"{nombre(100 * b.connu):>9} %{reprendre:>14}"
        )

    entete = f"{'':45}{'biens':>9}{'M m²':>10}{'possédé':>11}{'état su':>11}{'à reprendre':>14}"
    print(f"Bâtiments de l'État fin {x['annee']}\n{entete}")
    for genre in x["batiments"]:
        siens = [lot for lot in batis if lot.type == genre]
        print(ligne(genre, immobilier.bilan(siens, x["proprietaire"], x["a_reprendre"])))
    print(f"\nBureaux, par ministère\n{entete}")
    for nom, siens in immobilier.par_ministere(lot for lot in batis if lot.type == x["bureau"]).items():
        print(ligne(nom, immobilier.bilan(siens, x["proprietaire"], x["a_reprendre"])))
    print("\n« À reprendre » est la part des surfaces peu ou pas satisfaisantes, parmi celles dont l'état est connu")
    o, b = x["occupation"], regles(pays)["bureaux"]
    print(
        f"Un poste de travail occupe {nombre(o['valeur'], 2)} m² en {o['annee']}, contre {nombre(o['avant'], 2)} en {o['annee_avant']}. "
        f"La cible est de {b['cible']} m² par personne présente, un compte un peu différent ({x['source']})"
    )


def afficher_bureaux(pays: str, surface: float, personnes: float, prix: dict[str, float]) -> None:
    b, devise = regles(pays)["bureaux"], fiche(pays)["devise"]
    cible = prix.get("cible", b["cible"])
    if personnes <= 0:
        raise ValueError("Il faut au moins une personne")
    r = immobilier.reduire(
        surface, personnes, cible, prix.get("cout", 0), prix.get("travaux", 0), prix.get("prix", 0), prix.get("vendu", 0)
    )
    actuel = surface / personnes
    print(f"{nombre(actuel, 1)} m² par personne ; cible {nombre(cible)}, plafond {b['plafond']}")
    if not r.rendue:
        print("La cible est tenue : aucune surface à rendre")
        return
    print(f"Surface à rendre : {nombre(r.rendue)} m² sur {nombre(surface)}")
    if not prix.get("cout"):
        print("Ajouter cout= (loyer et charges par m² et par an) pour connaître l'économie")
        return
    print(
        f"Économie par an : {nombre(r.economie, 1)} M{devise} ; travaux : {nombre(r.travaux, 1)} ; ventes : {nombre(r.vente, 1)}"
    )
    print("Remboursé tout de suite par les ventes" if r.annees == 0 else f"Remboursé en {nombre(r.annees, 1)} ans")


def afficher_projets(pays: str) -> None:
    h, tous, devise = hypothese(pays), releves(pays), fiche(pays)["devise"]
    suivis, editions = numerique.suivre(tous), sorted({r.edition for r in tous})
    d = numerique.derive(suivis, h["editions"])
    print(f"Grands projets informatiques, {len(editions)} éditions de {editions[0]} à {editions[-1]}")
    print(f"{d.suivis} projets suivis sur au moins {h['editions']} éditions, du premier au dernier chiffre publié\n")
    print(f"  Coût en hausse                  {nombre(100 * d.en_hausse):>8} % des projets")
    print(f"  Coût en baisse                  {nombre(100 * d.en_baisse):>8} % des projets")
    print(f"  Hausse médiane                  {nombre(100 * d.hausse_mediane, 1):>8} %")
    print(f"  Coûts additionnés               {nombre(d.avant):>8} M{devise}, puis {nombre(d.apres)}")
    print(f"  Allongement médian              {nombre(d.allongement_median, 1):>8} an")
    print(f"\nHypothèse écrite avant le calcul : {h['hypothese']}")
    cout, duree = d.en_hausse > h["part_en_hausse"], d.allongement_median > h["annees_de_plus"]
    print(f"  Sur le coût : {'tenue' if cout else 'démentie'}. Sur la durée : {'tenue' if duree else 'démentie'}")
    gardes = [s for s in suivis if len(s.editions) >= h["editions"] and s.couts and s.editions[-1] == editions[-1]]
    print(f"\nLes plus fortes hausses parmi les projets encore en cours, en M{devise}")
    for s in sorted(gardes, key=lambda s: s.couts[0] - s.couts[1])[:8]:
        print(f"  {s.projet[:40]:42}{nombre(s.couts[0], 1):>8}{nombre(s.couts[1], 1):>9}   depuis {s.editions[0]}")
    print("Une hausse peut venir d'un projet élargi autant que d'un dérapage. Un projet renommé compte pour deux")


def afficher_avis(pays: str, objet: str, montant: float, jour: date) -> None:
    objets = {a.objet: a.nom for a in regles(pays)["avis"]}
    if objet not in objets:
        raise ValueError(f"Achat inconnu : {objet}. Au choix : {', '.join(objets)}")
    a, devise = numerique.avis_requis(regles(pays)["avis"], objet, montant, jour), fiche(pays)["devise"]
    print(f"{objets[objet]} : {nombre(montant, 1)} M{devise}, le {jour:%d/%m/%Y}")
    if a is None:
        print("Aucun avis à demander avant de commencer")
        return
    sens = {"acceptation": "sans réponse, l'achat peut se faire", "rejet": "sans réponse, l'achat est refusé"}[a.silence]
    print(f"Avis à demander avant de commencer, à partir de {nombre(a.seuil)} M{devise}. Réponse sous {a.jours} jours ; {sens}")
    print(f"Lu dans : {a.lien}")


def afficher_outils(pays: str) -> None:
    print("Outils de bureau à reprendre tels quels")
    for x in fiche(pays)["outils"]:
        print(f"  {x['besoin']:42}{x['outil']:18}{x.get('code', '')}".rstrip())


def _reglages(donnes: dict[str, str], admis: set[str]) -> dict[str, str]:
    if inconnus := set(donnes) - admis:
        raise ValueError(f"Réglage inconnu : {', '.join(sorted(inconnus))}. Au choix : {', '.join(sorted(admis)) or 'aucun'}")
    return donnes


def lancer_etat(options: list[str]) -> int:
    donnes = dict(o.split("=", 1) for o in options if "=" in o)
    pays = donnes.pop("pays", "fr")
    parties = {
        "personnel": afficher_personnel,
        "immobilier": afficher_immobilier,
        "projets": afficher_projets,
        "outils": afficher_outils,
    }
    try:
        match [o for o in options if "=" not in o]:
            case []:
                _reglages(donnes, set())
                for i, afficher in enumerate(parties.values()):
                    if i:
                        print()
                    afficher(pays)
            case [partie] if partie in parties:
                _reglages(donnes, set())
                parties[partie](pays)
            case ["recruter", entrees, mois]:
                r = _reglages(donnes, {"sorties", "mois_sorties", "ministere"})
                sorties, mois_sorties = float(r.get("sorties", 0)), int(r.get("mois_sorties", mois))
                afficher_recrutement(pays, float(entrees), int(mois), sorties, mois_sorties, r.get("ministere"))
            case ["bureaux", surface, personnes]:
                r = _reglages(donnes, {"cible", "cout", "travaux", "prix", "vendu"})
                afficher_bureaux(pays, float(surface), float(personnes), {k: float(v) for k, v in r.items()})
            case ["avis", objet, montant]:
                jour = _reglages(donnes, {"jour"}).get("jour")
                afficher_avis(pays, objet, float(montant), date.fromisoformat(jour) if jour else datetime.now(UTC).date())
            case _:
                print(__doc__)
                return 2
    except ValueError as e:
        print(e)
        return 2
    return 0
