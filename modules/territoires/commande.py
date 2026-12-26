"""`python lancer.py territoires`: which departments a reform brings money and jobs to, and which it takes them from.

python lancer.py territoires                                      # how the thirteen regions differ today
python lancer.py territoires reforme=reformes/tva-contre-prime.toml
python lancer.py territoires tva=-0.5 prestations:modestes=0.5    # measures written as for `menages`, in points of GDP
python lancer.py territoires fonctionnement=-1                    # fewer public purchases: where jobs go
python lancer.py territoires carbone=100                          # a carbon tax, before anyone burns less
python lancer.py territoires carbone=100 rendu                    # what households pay is given back, the same to each
python lancer.py territoires carbone=100 liste                    # the 96 departments one by one
python lancer.py territoires controles
"""

from pathlib import Path

from modules.branches.nombres import nombre
from modules.circuit.modele import MESURES
from modules.equilibre.modele import Choc
from modules.menages.effets import CLES, Part
from modules.territoires.lecture import (
    ANNEE_BRANCHES,
    Effet,
    argent,
    carbone,
    comptes_regionaux,
    depuis_fichier,
    effets,
    fossiles_paris,
    grouper,
    periodes,
    region,
)
from modules.territoires.modele import lire_departements

EXTREMES = 5
PAR_LES_ENTREPRISES = ("cotisations_employeurs", "impot_societes")


def _signe(x: float, decimales: int = 0) -> str:
    texte = nombre(x, decimales)
    return texte if texte.startswith("−") or round(x, decimales) == 0 else f"+{texte}"


def afficher_portrait() -> None:
    print("Les treize régions de métropole aujourd'hui\n")
    print(f"{'':28}{'Niveau de vie':>14}{'Pensions':>10}{'Solidarité':>12}{'Impôts':>9}{'CO2 brûlé':>14}")
    print(f"{'':28}{'€ par an':>14}{'% du revenu disponible':>31}{'t par ménage':>14}")
    par_region: dict[str, list] = {}
    for d in lire_departements():
        par_region.setdefault(region(d), []).append(d)
    par_region["Métropole"] = list(lire_departements())
    for nom, x in sorted(par_region.items(), key=lambda k: (k[0] == "Métropole", k[0])):
        revenu = sum(d.revenu for d in x)
        parts = [100 * sum(d.revenu * d.postes[p] for d in x) / revenu for p in ("pensions", "solidarite", "impots")]
        tonnes = sum(d.tonnes for d in x) / sum(d.menages for d in x)
        niveau = revenu / sum(d.personnes for d in x)
        print(
            f"{nom:28}{nombre(niveau):>14}{nombre(parts[0], 1):>10}{nombre(parts[1], 1):>12}{nombre(parts[2], 1):>9}{nombre(tonnes, 1):>14}"
        )
    print("\nCO2 brûlé : par les voitures et les chaudières des ménages")


def _ligne(e: Effet, avec_argent: bool, avec_emplois: bool) -> str:
    texte = f"{e.nom:28}"
    if avec_argent:
        texte += f"{_signe(e.par_habitant):>14}{_signe(e.part_du_revenu, 2):>13}"
    if avec_emplois:
        texte += f"{_signe(e.emplois / 1000, 1):>15}{_signe(e.part_des_emplois, 2):>15}"
    return texte


def afficher(tous: list[Effet], titre: str, liste: bool) -> None:
    print(titre + "\n")
    avec_argent, avec_emplois = any(e.argent for e in tous), any(e.emplois for e in tous)
    if not avec_argent and not avec_emplois:
        print("Ni l'argent des ménages le premier jour, ni les achats publics ne changent : rien à répartir ici")
        return
    entete = f"{'':28}" + (f"{'€ par habitant':>14}{'% du revenu':>13}" if avec_argent else "")
    print(entete + (f"{'Emplois (000)':>15}{'% des emplois':>15}" if avec_emplois else ""))

    def cle(e: Effet) -> float:
        return e.part_du_revenu if avec_argent else e.part_des_emplois

    lignes = sorted(tous if liste else grouper(tous, region), key=cle)
    for e in [*lignes, *grouper(tous, lambda d: "Métropole")]:
        print(_ligne(e, avec_argent, avec_emplois))
    if not liste:
        ordre = sorted(tous, key=cle)
        for nom, extremes in (
            ("Départements qui perdent le plus", ordre[:EXTREMES]),
            ("Qui gagnent le plus", ordre[: -EXTREMES - 1 : -1]),
        ):
            if extremes and (cle(extremes[0]) < 0) == (nom[0] == "D"):
                print(f"\n{nom}, en % {'du revenu' if avec_argent else 'des emplois'}")
                print("  " + ", ".join(f"{e.nom} {_signe(cle(e), 2)}" for e in extremes))
    if avec_argent:
        print(
            "\nArgent : le premier jour, avant que chacun réagisse. À l'intérieur d'un département, des ménages gagnent et d'autres perdent"
        )
    if avec_emplois:
        print(
            "Emplois : une fois le travail passé d'une branche à l'autre. Le total du pays ne change pas,\n"
            "personne ne déménage, et les agriculteurs à leur compte ne sont pas comptés"
        )


def afficher_controles() -> None:
    print("Part de chaque région, comparée aux comptes régionaux de l'Insee")
    for r in comptes_regionaux():
        pire = max(r.ecarts, key=lambda k: abs(r.ecarts[k]))
        print(f"  {r.nom:34}{r.tenues} régions sur {len(r.ecarts)} à moins de 10 % ; pire : {pire}, {_signe(r.ecarts[pire])} %")
    publie, obtenu, source = fossiles_paris()
    print("\nÉnergies fossiles rapportées au revenu, Paris et petite couronne, 1 pour la moyenne du pays")
    print(f"  publié {nombre(publie, 2)}, obtenu {nombre(obtenu, 2)}. {source}")
    print("\nEmplois : ce que les branches présentes annonçaient, et ce qui est arrivé")
    for p in periodes():
        print(
            f"  {p.debut}-{p.fin} : bon sens pour {p.bon_sens} départements sur {p.departements}, corrélation {nombre(p.correlation, 2)}"
        )
    print(
        "\nLes branches présentes n'expliquent donc qu'une partie de ce qui arrive à un département : lire un sens, pas un chiffre exact"
    )


def lancer_territoires(options: list[str]) -> int:
    parts, choc, fichier, prix, drapeaux, titres = [], {}, None, None, set(), []
    try:
        for o in options:
            gauche, egal, valeur = o.partition("=")
            nom, _, cle = gauche.partition(":")
            if o in ("rendu", "liste", "controles"):
                drapeaux.add(o)
            elif nom == "carbone" and egal:
                prix = float(valeur.replace(",", "."))
                titres.append(f"taxe carbone de {nombre(prix)} € par tonne")
            elif nom == "reforme" and egal:
                fichier = Path(valeur)
            elif nom in MESURES and egal:
                parts.append(Part(nom, float(valeur.replace(",", ".")), cle or "actuelle"))
                titres.append(
                    f"{nom.replace('_', ' ')} {_signe(parts[-1].montant, 2)} point de PIB" + (f", {CLES[cle]}" if cle else "")
                )
            else:
                raise ValueError(
                    f"Inconnu : {o}. Mesures : {', '.join(MESURES)}. Aussi : reforme=, carbone=, rendu, liste, controles"
                )
        if "controles" in drapeaux:
            if len(options) > 1:
                raise ValueError("nothing else is read with `controles`")
            afficher_controles()
            return 0
        if fichier and (parts or prix is not None):
            raise ValueError("a reform is read alone")
        if "rendu" in drapeaux and prix is None:
            raise ValueError("`rendu` goes with `carbone=`")
        if not (parts or fichier or prix is not None):
            if "liste" in drapeaux:
                raise ValueError("`liste` goes with a measure, a reform or a carbon tax")
            afficher_portrait()
            return 0
        if fichier:
            parts, choc, titre = depuis_fichier(fichier)
            montants = argent(parts)
        else:
            montants = argent(parts)
            if prix is not None:
                montants = [a + b for a, b in zip(montants, carbone(prix, "rendu" in drapeaux), strict=True)]
                if "rendu" in drapeaux:
                    titres.append("ce que paient les ménages rendu à parts égales")
            sommes = {m: sum(p.montant for p in parts if p.mesure == m) for m in ("fonctionnement", "investissement")}
            choc = Choc(carbone=prix or 0.0, depense=sommes["fonctionnement"], investissement=sommes["investissement"])
            titre = " ; ".join(titres)
            titre = titre[:1].upper() + titre[1:]
        titre += f". Emplois par branche de {ANNEE_BRANCHES}" if choc != Choc() else ""
        afficher(effets(montants, choc), titre, "liste" in drapeaux)
        if any(p.montant and p.mesure in PAR_LES_ENTREPRISES for p in parts):
            print(
                "Ce qui passe par les entreprises n'est pas compté ici : cela arrive plus tard aux ménages, par l'emploi et les prix"
            )
    except (ValueError, OSError) as e:
        print(e)
        return 2
    return 0
