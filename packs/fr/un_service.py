"""One public service at a time: who funds this ministry, hospital or commune, and what it spends on.

`python -m packs.fr.un_service` downloads the extracts into `packs/fr/un_service/extraits/`.
`niveau_service()` gives the last level of the map: families of services, each with the lines its accounts share and one row of
amounts for each member. There are some 38 000 members, so the page builds the drawing of the one that is asked for
(`ecran/services.js`), instead of holding a drawing for each.

A family is {nom, annee, note, source, lignes, membres}. A line is {nom, cote, groupe, note, ouvre, lecture}: `cote` says whether
the money comes in or goes out. A member is [code, name, place, inhabitants, link, amounts], in thousands of euros, in the
order of the lines. A negative amount is money that runs the other way, and the page draws it on the other side. What comes in and
what goes out are never forced to agree: the page shows the difference as money put aside or taken from what was left.
"""

import csv
import io
import json
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from functools import cache
from pathlib import Path

from packs.commun import Dossier
from packs.etages_par_fiche import _plus_long
from packs.fr.budget_etat import CATEGORIES, _nombre, ministere
from packs.fr.budget_etat import DOSSIER as BUDGET
from packs.fr.donnees_publiques import exporter, fiche, telecharger
from packs.fr.un_a_un import COMMUNES, GROUPEMENTS, SOMMES, _insee
from packs.fr.un_a_un import dossier as etage

DOSSIER = Dossier(Path(__file__).parent / "un_service")
FINANCES = "Ministère de l'économie et des finances"
GEO = "https://geo.api.gouv.fr"
HOSPIDIAG = "https://static.data.gouv.fr/resources/hospi-diag/20170718-151239/hospidiag_opendata_2015.xlsx"
JEU_OPERATEURS = "plf-2027-operateurs-budgets-initiaux-compte-resultat"
OPERATEURS = {
    "subvention_etat": "subvention_de_l_etat", "service_public": "subvention_pour_charges_de_service_public",
    "transferts": "transferts", "fiscalite": "fiscalite_affectee", "autres_subventions": "autres_subventions",
    "autres_produits": "autres_produits", "perte": "resultat_perte", "personnel": "personnel",
    "fonctionnement": "fonctionnement_autre_que_les_charges_de_personnel", "intervention": "intervention",
    "benefice": "resultat_benefice",
}  # fmt: skip
HOPITAUX = {
    "produits": "CI_F1_D", "activite": "CI_F2_D", "missions": "CI_F3_D", "dotation": "CI_F6_D", "charges": "CI_F7_D",
    "charges_mco": "CI_F8_D",
}  # fmt: skip
SORTES_HOPITAUX = {"CH": "public", "CHR": "public", "CLCC": "centre de lutte contre le cancer", "EBNL": "privé non lucratif"}


@cache
def _fiche() -> dict:
    return DOSSIER.toml("services.toml")


# Extracts


def _colonnes(famille: str) -> list[str]:
    return [x["colonne"] for x in _fiche()["familles"][famille]["lignes"]]


def _milliers(x: str | float | None, unite: float = 1.0) -> int:
    return round(float(x or 0) * unite)


def _extraire_communes() -> dict:
    e, colonnes = etage(COMMUNES).toml("etage.toml"), _colonnes("communes")
    noms = {x["code"]: x["nom"] for x in json.loads(telecharger(f"{GEO}/communes?fields=nom,code"))}
    lignes = []
    for x in exporter(e["reperes"], select=",".join(("dep", "icom", "inom", "pop1", *colonnes))):
        code = _insee(x["dep"], x["icom"])
        if x["pfcaf"]:
            lignes.append((code, noms.get(code, x["inom"].title()), _milliers(x["pop1"]), *(_milliers(x[c]) for c in colonnes)))
    notice = fiche(e["reperes"]) | {"titre": "Comptes individuels des communes en 2025", "producteur": FINANCES}
    return DOSSIER.figer_table("communes", ("code", "nom", "habitants", *colonnes), sorted(lignes), notice)


def _par_ligne(lignes: list[dict[str, str]]) -> dict[str, dict[tuple[str, str], float]]:
    """For each `ident`, what each line of the chart of accounts brought in or paid out, in euros."""
    regles, sortie = Dossier(Path(__file__).parent / "local").toml("comptes.toml"), defaultdict(lambda: defaultdict(float))
    hors_dette = tuple(etage("regions").toml("etage.toml")["dette"]["hors_remboursement"])
    for x in lignes:
        compte = x["compte"]
        debit, credit = float(x["d"] or 0) - float(x["od"] or 0), float(x["c"] or 0) - float(x["oc"] or 0)
        if compte[0] not in "1267" or _plus_long(compte, regles["hors_flux"]) or not (debit or credit):
            continue
        if not (regle := _plus_long(compte, regles["comptes"])):
            continue
        sens, m = regle.get("sens", "depense" if compte[0] in "26" else "recette"), sortie[x["ident"]]
        if compte.startswith(hors_dette):  # a cash line drawn and paid back within the year: only what is left of it counts
            m["entre" if credit > debit else "sort", regle["nom"]] += abs(credit - debit)
        elif sens == "deux":
            m["entre", regle["nom"]] += credit
            m["sort", regle["nom"]] += debit
        elif sens == "depense":
            m["sort", regle["nom"]] += debit - credit
        else:
            m["entre", regle["nom"]] += credit - debit
    return sortie


def _extraire_groupements() -> dict:
    """Every grouping's accounts, added up by the lines of the chart: account by account they would take too much room."""
    e = etage(GROUPEMENTS).toml("etage.toml")
    champs, categories = "siren,lbudg,compte", ",".join(f'"{c}"' for c in e["categories"])
    ou = f'cbudg="1" and exer="{e["annee"]}" and categ in ({categories})'
    lignes = [x | {"ident": x["siren"]} for x in exporter(e["jeu"], select=f"{champs},{SOMMES}", group_by=champs, where=ou)]
    geo = {x["code"]: x for x in json.loads(telecharger(f"{GEO}/epcis?fields=nom,code,population,codesDepartements"))}
    secours, comptes = {x["siren"]: x["lbudg"].title() for x in lignes}, _par_ligne(lignes)
    cles, table = sorted({k for m in comptes.values() for k in m}), []
    for siren, m in sorted(comptes.items()):
        g = geo.get(siren, {})
        entete = (siren, g.get("nom", secours[siren]), g.get("population", ""), " ".join(g.get("codesDepartements", [])))
        table.append((*entete, *(round(m.get(k, 0) / 1e3) or "" for k in cles)))
    notice = fiche(e["jeu"]) | {"titre": "Balances comptables des groupements à fiscalité propre", "producteur": FINANCES}
    return DOSSIER.figer_table("groupements", ("code", "nom", "habitants", "lieu", *(f"{c}:{n}" for c, n in cles)), table, notice)


def _extraire_operateurs() -> dict:
    lignes = []
    for x in exporter(JEU_OPERATEURS):
        nom = next(v for k, v in x.items() if k.startswith("operateur_ou_categorie"))
        montants = (_milliers(x[f"cr_{c}_bi_2026"], 1e-3) for c in OPERATEURS.values())
        lignes.append((" ".join(nom.split()), x["nombre_d_operateurs"], x["siren_si_un_seul_operateur"], *montants))
    notice = fiche(JEU_OPERATEURS) | {"titre": "Opérateurs de l'État : budgets initiaux pour 2026", "producteur": FINANCES}
    return DOSSIER.figer_table("operateurs", ("nom", "nombre", "siren", *OPERATEURS), sorted(lignes), notice)


def _feuille(octets: bytes, contient: str) -> list[dict[str, str]]:
    """The sheet of an Excel file whose header holds this name, as rows keyed by the header."""
    n = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(io.BytesIO(octets)) as z:
        partages = ["".join(t.text or "" for t in s.iter(f"{n}t")) for s in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        for f in sorted(x for x in z.namelist() if x.startswith("xl/worksheets/sheet")):
            lignes = []
            for rang in ET.fromstring(z.read(f)).iter(f"{n}row"):
                ligne = {}
                for c in rang:
                    if (v := c.find(f"{n}v")) is not None:
                        lettres = re.match("[A-Z]+", c.get("r"))[0]
                        ligne[lettres] = (partages[int(v.text)] if c.get("t") == "s" else v.text).strip()
                lignes.append(ligne)
            if lignes and contient in lignes[0].values():
                return [{lignes[0][k]: v for k, v in x.items() if k in lignes[0]} for x in lignes[1:]]
    raise ValueError(f"no sheet has a column {contient}")


def _extraire_hopitaux() -> dict:
    """The hospitals that keep public accounts. Sites of one hospital all carry its accounts: they make one row."""
    comptes = defaultdict(list)
    for x in _feuille(telecharger(HOSPIDIAG), "CI_F1_D"):
        montants = tuple(x.get(c, "") if re.fullmatch(r"-?\d+", x.get(c, "")) else "" for c in HOPITAUX.values())
        if x["cat"] in SORTES_HOPITAUX and montants[0] and montants[4]:
            comptes[montants[0], montants[4]].append((x, montants))
    lignes = []
    for sites in comptes.values():
        # A site may leave out an amount that another gives: the fullest row is kept, under the lowest number.
        montants = max((m for _, m in sites), key=lambda m: sum(map(bool, m)))
        x = min((s for s, _ in sites), key=lambda s: s["finess"])
        lignes.append((x["finess"], x["rs"], SORTES_HOPITAUX[x["cat"]], str(len(sites)), *montants))
    notice = {"titre": "Hospi Diag, données 2015", "producteur": "Agence nationale d'appui à la performance (Anap)"}
    notice |= {"source": "https://www.data.gouv.fr/datasets/hospi-diag", "fichier": HOSPIDIAG, "licence": "Licence Ouverte"}
    return DOSSIER.figer_table("hopitaux", ("finess", "nom", "statut", "sites", *HOPITAUX), sorted(lignes), notice)


def extraire() -> None:
    DOSSIER.ecrire_manifeste(
        {
            "communes": _extraire_communes(),
            "groupements": _extraire_groupements(),
            "operateurs": _extraire_operateurs(),
            "hopitaux": _extraire_hopitaux(),
        }
    )


# The level


def _source(titre: str, x: dict, producteur: str = FINANCES) -> dict:
    return {
        "titre": titre or x["titre"],
        "producteur": x.get("producteur", producteur),
        "url": x["source"],
        "extrait_le": x["extrait_le"],
    }


def _lignes_simples(famille: str) -> tuple[list[dict], list[dict]]:
    """A family's lines as the page reads them, and as its file writes them."""
    ecrites = _fiche()["familles"][famille]["lignes"]
    return [{k: v for k, v in x.items() if k not in ("colonne", "reste")} for x in ecrites], ecrites


def _montants(x: dict[str, str], ecrites: list[dict], unite: float = 1.0) -> list[int]:
    """A row's amounts in the order of the lines. A `reste` line keeps what the lines it names leave of its published total."""
    lus = {c["colonne"]: float(x[c["colonne"]] or 0) * unite for c in ecrites}
    sortie = []
    for c in ecrites:
        moins = c.get("reste") or []
        if moins is True:  # every other line of the same total
            moins = [y["colonne"] for y in ecrites if y is not c and y["cote"] == c["cote"]]
        sortie.append(round(lus[c["colonne"]] - sum(lus[m] for m in moins)))
    return sortie


def _membre(code: str, nom: str, montants: list[int], lieu: str = "", habitants: int = 0, lien: str = "") -> list:
    while montants and not montants[-1]:
        montants.pop()
    return [code, nom, lieu, habitants, lien, montants]


def _communes() -> tuple[list[dict], list[list]]:
    lignes, ecrites = _lignes_simples("communes")
    groupement = {x["code"]: x["groupement"] for x in etage(COMMUNES).lire_table("membres")}
    connus = {x["code"] for x in DOSSIER.lire_table("groupements")}
    membres = []
    for x in DOSSIER.lire_table("communes"):
        siren, code = groupement.get(x["code"], ""), x["code"]
        lien = f"groupements:{siren}" if siren in connus else ""
        lieu = code[:3] if code.startswith("97") else code[:2]
        membres.append(_membre(code, x["nom"], _montants(x, ecrites), lieu, int(x["habitants"]), lien))
    return lignes, membres


def _groupe(cote: str, regle: dict) -> str:
    """The group of a line of the chart of accounts, by the first rule of `services.toml` that fits it."""
    for r in _fiche()["comptes"][cote]:
        if all(regle.get(k) in r[k] for k in ("operation", "autre") if k in r):
            return r["groupe"]
    raise ValueError(f"no group for {regle['nom']}")


def _par_comptes(donnees: dict[str, tuple[dict, dict[tuple[str, str], float]]]) -> tuple[list[dict], list[list]]:
    """Members read by the chart of accounts: {code: (who, {(side, line): thousands of euros})}."""
    regles, noms = Dossier(Path(__file__).parent / "local").toml("comptes.toml")["comptes"], _fiche()["noms_comptes"]
    par_nom = {}
    for r in regles.values():
        par_nom.setdefault(r["nom"], r)
    vus = {k for _, m in donnees.values() for k in m}
    cles = [(cote, nom) for cote in ("entre", "sort") for nom in par_nom if (cote, nom) in vus]
    lignes = [{"nom": noms.get(n, {}).get(c, n), "cote": c, "groupe": _groupe(c, par_nom[n])} for c, n in cles]
    membres = [_membre(code, montants=[round(m.get(k, 0)) for k in cles], **qui) for code, (qui, m) in donnees.items()]
    return lignes, membres


def _groupements() -> tuple[list[dict], list[list]]:
    donnees = {}
    for x in DOSSIER.lire_table("groupements"):
        qui = {"nom": x["nom"], "lieu": x["lieu"], "habitants": int(x["habitants"] or 0)}
        donnees[x["code"]] = (qui, {tuple(k.split(":", 1)): float(v) for k, v in x.items() if ":" in k and v})
    return _par_comptes(donnees)


def _plat(nom: str) -> str:
    return re.sub(r"[^a-z]", "", unicodedata.normalize("NFD", nom).encode("ascii", "ignore").decode().lower())


def _collectivites(famille: str) -> tuple[list[dict], list[list]]:
    officiels, noms = _fiche()["noms_officiels"], {}
    for x in etage(famille).lire_table("membres"):
        brut = _plat(x["nom"])  # "Dep Du Val-De-Marne"
        trouves = [n for n in officiels[famille] if brut.endswith(_plat(n))]
        noms[x["ident"]] = officiels["autres"].get(x["nom"]) or max(trouves, key=len, default=x["nom"])
    comptes = _par_ligne(etage(famille).lire_table("balances"))
    return _par_comptes(
        {k: ({"nom": noms[k]}, {c: v / 1e3 for c, v in m.items()}) for k, m in sorted(comptes.items(), key=lambda y: noms[y[0]])}
    )


BUDGETS = {
    "BG": "Budget général de l'État", "BA": "Budgets annexes de l'État", "CAS": "Recettes réservées de l'État (comptes spéciaux)",
    "CCF": "Prêts et avances de l'État (comptes de concours financiers)",
}  # fmt: skip


def _noms_ministeres() -> dict[str, str]:
    acteurs = Dossier(Path(__file__).parent).toml("institutions.toml")["acteurs"]
    return {k: x["nom"] for k, x in acteurs.items() if k.startswith("ministere_") or k == "premier_ministre"}


def _ministeres() -> tuple[list[dict], list[list]]:
    natures, noms = _fiche()["familles"]["ministeres"]["natures"], _noms_ministeres()
    sommes: dict[str, dict[tuple, float]] = defaultdict(lambda: defaultdict(float))
    for x in BUDGET.lire_table("plf_2025_depenses"):
        m, v = sommes[ministere(x["ministere"], x["programme"])], _nombre(x["credit_de_paiement"]) / 1e3
        nature = CATEGORIES[x["categorie"]][0]
        m["entre", x["typebudget"], "", ""] += v
        m["sort", nature, natures.get(nature, "autres_depenses"), "nature"] += v
        m["sort", " ".join(x["libelle_programme"].split()), " ".join(x["libelle_mission"].split()), "programme"] += v
    cles = sorted({k for m in sommes.values() for k in m}, key=lambda k: (k[0], k[3], k[2], k[1]))
    lignes = [
        {"nom": BUDGETS.get(nom, nom), "cote": cote, "groupe": groupe, "lecture": lecture, "ouvre": ["public", "S1311"] if cote == "entre" else None}
        for cote, nom, groupe, lecture in cles
    ]  # fmt: skip
    membres = [
        _membre(c, noms[c], [round(m.get(k, 0)) for k in cles]) for c, m in sorted(sommes.items(), key=lambda y: noms[y[0]])
    ]
    return lignes, membres


def _operateurs() -> tuple[list[dict], list[list]]:
    lignes, ecrites = _lignes_simples("operateurs")
    tutelle = {}
    for x in BUDGET.lire_table("operateurs_liste"):
        tutelle[" ".join(x["nom_categorie"].split())] = f"ministeres:{ministere(x['code_ministere'], x['programme'])}"
    membres = []
    for i, x in enumerate(DOSSIER.lire_table("operateurs")):
        lus = _montants(x, ecrites)
        nom = x["nom"] + (f" ({x['nombre']} établissements)" if int(x["nombre"] or 1) > 1 else "")
        membres.append(_membre(x["siren"] or f"famille{i}", nom, lus, lien=tutelle.get(x["nom"], "")))
    return lignes, membres


def _hopitaux() -> tuple[list[dict], list[list]]:
    lignes, ecrites = _lignes_simples("hopitaux")
    membres, connus = [], _fiche()["noms_hopitaux"]
    for x in DOSSIER.lire_table("hopitaux"):
        lieu = x["finess"][:3] if x["finess"].startswith("97") else x["finess"][:2]
        autres = int(x["sites"]) - 1
        nom = connus.get(x["finess"]) or x["nom"] + (
            f" et {autres} autre{'s' * (autres > 1)} site{'s' * (autres > 1)}" * bool(autres)
        )
        statut = "" if x["statut"] == "public" else f" ({x['statut']})"
        membres.append(_membre(x["finess"], nom + statut, _montants(x, ecrites, 1e-3), lieu))
    return lignes, membres


def _branches() -> tuple[list[dict], list[list]]:
    d = Dossier(Path(__file__).parent / "social")
    noms = {k: x["nom"] for k, x in d.toml("branches.toml")["acteurs"].items()}
    with open(d.racine / "branches_2026.csv", encoding="utf-8") as f:
        ecrites = list(csv.DictReader(f))
    sommes = defaultdict(lambda: defaultdict(float))
    for x in ecrites:
        sort = x["de"].startswith("branche_")
        sommes[x["de"] if sort else x["vers"]]["sort" if sort else "entre", x["detail"]] += float(x["montant"]) * 1e3
    cles = sorted({k for m in sommes.values() for k in m})
    lignes = [{"nom": nom, "cote": cote} for cote, nom in cles]
    return lignes, [_membre(c, noms[c], [round(m.get(k, 0)) for k in cles]) for c, m in sommes.items()]


LECTEURS = {
    "ministeres": _ministeres, "operateurs": _operateurs, "hopitaux": _hopitaux, "communes": _communes,
    "groupements": _groupements, "departements": lambda: _collectivites("departements"),
    "regions": lambda: _collectivites("regions"), "branches": _branches,
}  # fmt: skip


def _sources() -> dict[str, dict]:
    ici, budget = DOSSIER.manifeste(), BUDGET.manifeste()
    sources = {k: _source("", ici[k]) for k in ("operateurs", "hopitaux", "communes", "groupements")}
    sources["ministeres"] = _source("Projet de loi de finances pour 2025 : dépenses par destination", budget["plf_2025_depenses"])
    for k, nom in (("departements", "départements"), ("regions", "régions")):
        sources[k] = _source(f"Balances comptables des {nom} en 2025", etage(k).manifeste()["balances"])
    return sources


def niveau_service() -> dict:
    f, sources, familles = _fiche(), _sources(), {}
    sources["branches"] = f["familles"]["branches"]["source"]
    for code, lire in LECTEURS.items():
        x = f["familles"][code]
        lignes, membres = lire()
        lignes = [{k: v for k, v in li.items() if v} for li in lignes]
        familles[code] = {k: x[k] for k in ("nom", "annee", "note", "prevu") if k in x} | {
            "source": code,
            "lignes": lignes,
            "membres": membres,
        }
    connus = {f"{c}:{m[0]}" for c, x in familles.items() for m in x["membres"]}
    for x in familles.values():
        for m in x["membres"]:  # a ministry created since the budget of 2025 has no account to open
            m[4] = m[4] if m[4] in connus else ""
    tous = f["familles"]["hopitaux"]["ensemble"]
    sources["hopitaux_ensemble"] = tous["source"]
    familles["hopitaux"]["ensemble"] = {k: tous[k] for k in ("nom", "annee", "note", "lignes")} | {"source": "hopitaux_ensemble"}
    return {
        "titre": "Un service",
        "familles": familles,
        "groupes": f["groupes"],
        "lectures": {"nature": {"nom": "Par type de dépense"}, "programme": {"nom": "Par programme"}},
        "sources": sources,
        "absents": [{"nom": nom, "raison": raison} for nom, raison in f["absents"].items()],
    }


if __name__ == "__main__":
    extraire()
    print({c: len(x["membres"]) for c, x in niveau_service()["familles"].items()})
