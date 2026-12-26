"""Do the branches hold together, and do they give the figures that others publish?"""

from pathlib import Path

from modules.branches.modele import Contenu, Modele
from modules.branches.nombres import nombre, pourcent
from modules.branches.prix import Carbone, repercuter
from modules.branches.scenarios import lire_scenario
from modules.dette_publique.controles import Controle, Ligne
from packs.ocde_branches import charger, chiffres_publies, contenu_publie, emissions, fiche_pays
from socle.branches import erreurs_de_comptes, erreurs_de_debouches

TOLERANCE_CONTENU = 0.02  # 2 points: the published figures come from world tables with other conventions
TOLERANCE_ORDRE = 0.25  # for an order of magnitude, as for the debt
SCENARIOS = Path(__file__).parents[2] / "scenarios" / "branches"
INTERIEUR = ("menages", "administrations", "investissement")


def part_etrangere(m: Modele, mesure: str) -> float:
    """Foreign share of value added. Goods imported and sold abroad as they are do not count as exports here."""
    if mesure == "exportations":
        c = m.contenu("exportations")
        return Contenu(c.valeur_ajoutee, c.importations - sum(m.t.demande_importee["exportations"].values()), 0.0).part_importee
    usages = {"demande_interieure": INTERIEUR, "consommation": INTERIEUR[:2], "investissement": INTERIEUR[2:]}[mesure]
    contenus = [m.contenu(u) for u in usages]
    return Contenu(sum(c.valeur_ajoutee for c in contenus), sum(c.importations for c in contenus), 0.0).part_importee


def _etat(ecart: float, tolerance: float) -> str:
    return "ok" if abs(ecart) <= tolerance else "echec"


def identites(code: str) -> Controle:
    p, lignes = fiche_pays(code), []
    attendu = f"écart sous {nombre(p['arrondi'])} M{p['monnaie']}"
    for annee in p["annees"]:
        t = charger(code, annee)
        for objet, erreurs in (
            ("Production = achats + valeur ajoutée", erreurs_de_comptes(t)),
            ("Production = ventes", erreurs_de_debouches(t)),
        ):
            branche, pire = max(erreurs.items(), key=lambda x: abs(x[1]))
            etat = _etat(pire, p["arrondi"])
            detail = f", branche {branche}, soit {pourcent(abs(pire) / t.comptes[branche].production, 1)} de sa production"
            lignes.append(
                Ligne(
                    f"{objet}, {annee}",
                    attendu,
                    f"{nombre(abs(pire))} M{p['monnaie']} au plus{detail if etat != 'ok' else ''}",
                    etat,
                    "Écart présent dans les tableaux publiés, montré et jamais corrigé" if etat != "ok" else "",
                )
            )
    return Controle("Les branches s'équilibrent", lignes)


def contenus(code: str) -> Controle:
    lignes = []

    def comparer(objet: str, mesure: str, annee: int, publie: float, source: str) -> None:
        obtenu = part_etrangere(Modele(charger(code, annee)), mesure)
        etat = _etat(obtenu - publie, TOLERANCE_CONTENU)
        lignes.append(Ligne(f"{objet}, {annee}", f"{pourcent(publie, 1)} ({source})", pourcent(obtenu, 1), etat))

    for k in chiffres_publies(code)["contenus"]:
        comparer(k["objet"], k["mesure"], k["annee"], k["valeur"] / 100, k["source"].split(",")[0])
    noms = {
        "FD_VA_SH": ("Part étrangère dans la demande finale intérieure", "demande_interieure"),
        "CONS_VA_SH": ("Part étrangère dans la consommation", "consommation"),
        "GFCF_VA_SH": ("Part étrangère dans l'investissement", "investissement"),
        "EXGR_FVA": ("Part étrangère dans les exportations", "exportations"),
    }
    annee = fiche_pays(code)["annees"][-1]
    publies = contenu_publie(code, annee)
    for serie, (objet, mesure) in noms.items():
        comparer(objet, mesure, annee, publies[serie], "OCDE")
    return Controle("La part étrangère publiée est retrouvée, à 2 points près", lignes, origine="calcul")


def ordres_de_grandeur(code: str) -> Controle:
    """What others find for a price shock and for the emissions due to the country's own spending."""
    lignes = []

    def comparer(objet: str, k: dict, obtenu: float, unite: str, decimales: int) -> None:
        etat = _etat(obtenu / k["valeur"] - 1, TOLERANCE_ORDRE)
        attendu = f"environ {nombre(k['valeur'], decimales)} {unite} ({k['source'].split(',')[0]})"
        lignes.append(Ligne(objet, attendu, f"{nombre(obtenu, decimales)} {unite}", etat, k.get("note", "")))

    publies = chiffres_publies(code)
    for k in publies["prix"]:
        s = lire_scenario(SCENARIOS / k["scenario"])
        m = Modele(charger(code, s.annee))
        hausse = repercuter(m, s.prix_importations, reglages=s.reglages).menages / m.t.demande_prix_payes["menages"]
        comparer(f"{s.nom} : prix payés par les ménages", k, 100 * hausse, "point", 2)
    for k in publies["emissions"]:
        usages = Carbone(Modele(charger(code, k["annee"])), emissions(code, k["annee"])).par_usage(k["gaz"])
        obtenu = sum(usages[u] for u in INTERIEUR) / 1e6
        comparer(f"Émissions des branches pour la demande intérieure, {k['annee']}", k, obtenu, "Mt", 0)
    if not lignes:
        lignes.append(Ligne("Effet d'un choc de prix et émissions", "une estimation publiée", "aucune relevée", "absent"))
    return Controle("Les ordres de grandeur extérieurs sont respectés", lignes, origine="calcul")


def controler(code: str) -> list[Controle]:
    return [identites(code), contenus(code), ordres_de_grandeur(code)]
