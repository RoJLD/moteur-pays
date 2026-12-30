"""One public service at a time: who funds this ministry, hospital or commune, and what it spends on.

`python -m packs.fr.un_service` downloads the extracts into `packs/fr/un_service/extraits/`; with names after it, only those.
`niveau_service()` gives the last level of the map: families of services, each with the lines its accounts share and one row of
amounts for each member. There are some 55 000 members, so the page builds the drawing of the one that is asked for
(`ecran/services.js`), instead of holding a drawing for each.

A family is {nom, annee, note, source, lignes, membres}. A line is {nom, cote, groupe, note, ouvre, lecture, statut}: `cote` says whether
the money comes in or goes out. A member is [code, name, place, inhabitants, link, amounts], in thousands of euros, in the
order of the lines. A negative amount is money that runs the other way, and the page draws it on the other side. What comes in and
what goes out are never forced to agree: the page shows the difference as money put aside or taken from what was left.
"""

import csv
import io
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from functools import cache, partial
from pathlib import Path

from packs.commun import Dossier
from packs.etages_par_fiche import _plus_long
from packs.fr.budget_etat import CATEGORIES, _nombre, ministere
from packs.fr.budget_etat import DOSSIER as BUDGET
from packs.fr.donnees_publiques import SITE, exporter, fiche, lire_csv, telecharger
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


def _decimal(x: str) -> float:
    """ "1 034 420,42", or nothing."""
    propre = "".join(x.split()).replace(",", ".")
    return float(propre) if propre else 0.0


def _extraire_ministeres() -> dict:
    """What the State spent: one row for each programme and each category, or each title when the file gives no category."""
    f = _fiche()["familles"]["ministeres"]
    e, annee, sommes = f["execution"], f["annee"], defaultdict(float)
    jeu = e["jeu"].format(annee=annee)
    for p in e["pieces"]:
        url = f"{SITE}/api/explore/v2.1/catalog/datasets/{jeu}/attachments/{p['piece'].format(annee=annee)}"
        octets = telecharger(url)
        try:
            lignes = lire_csv(octets)
        except UnicodeDecodeError:
            lignes = lire_csv(octets, "cp1252")
        for x in lignes:
            # "Navigation aérienne - 612" or "612- Navigation aérienne"; a row without a number is a subtotal.
            m = re.fullmatch(r"(?:(\d{3}) *- *(.+)|(.+?) *- *(\d{3}))", " ".join(x[p["programme"]].split()))
            if not m or not (montant := _decimal(x[p["montant"]])):
                continue
            titre = re.match(r"Titre (\d)", x[p["titre"]])
            if not titre and not x[p["titre"]].startswith("Autres titres"):
                continue  # how the budget is balanced, not a spending
            b = p["budget"]
            budget = b if isinstance(b, str) else b[x[b["colonne"]]]
            cle = budget, m[1] or m[4], m[2] or m[3], " ".join(x.get(p.get("mission"), "").split())
            sommes[*cle, titre[1] if titre else "", x.get(p.get("categorie"), "")] += montant
    table = [(*k, f"{v:.2f}") for k, v in sorted(sommes.items())]
    notice = fiche(jeu) | {"titre": e["titre"].format(annee=annee), "producteur": FINANCES}
    return DOSSIER.figer_table(
        "ministeres", ("budget", "programme", "nom", "mission", "titre", "categorie", "montant"), table, notice
    )


def _extraire_ofgl(famille: str) -> dict:
    """The accounts of a family of local bodies, one row a body, in thousands of euros: its lines, then its published totals."""
    o, f = _fiche()["ofgl"], _fiche()["familles"][famille]
    colonnes = {x["agregat"]: x["colonne"] for x in o["lignes"]} | {v: f"total_{k}" for k, v in o["totaux"].items()}
    agregats, corps = ",".join(f'"{a}"' for a in colonnes), {}
    lus: dict[str, str] = {}  # the dataset that gave each body
    for j in f["jeux"]:
        champs = list(dict.fromkeys(["siren", j["code"], j["nom"], *([j["lieu"]] if "lieu" in j else []), "agregat"]))
        ou = [o["ou"].format(annee=f["annee"]), f"agregat in ({agregats})", *([j["ou"]] if "ou" in j else [])]
        cles = ",".join(champs)
        demande = {"select": f"{cles},sum(montant) as total", "group_by": cles, "where": " and ".join(ou)}
        for x in exporter(j["jeu"], o["site"], **demande):
            if lus.setdefault(x["siren"], j["jeu"]) != j["jeu"]:
                continue
            # A body may be written under two names, or have several budgets: the first name met is kept.
            lieu = " ".join(re.findall(r"\w+", x.get(j.get("lieu"), "")))
            cle = " ".join(j.get("lien", [])), x[j["code"]]
            qui = corps.setdefault(cle, ([" ".join(x[j["nom"]].split()), lieu], defaultdict(float)))
            qui[1][colonnes[x["agregat"]]] += float(x["total"] or 0)
    table = [
        (lien, code, *qui, *(_milliers(m[c], 1e-3) or "" for c in colonnes.values()))
        for (lien, code), (qui, m) in sorted(corps.items())
        if any(m.values())
    ]
    rang = 4  # the columns nobody fills are left out
    gardes = [i for i in range(rang + len(colonnes)) if i < rang or any(x[i] for x in table)]
    champs = ("lien", "code", "nom", "lieu", *colonnes.values())
    table = [tuple(x[i] for i in gardes) for x in table]
    notice = fiche(f["jeux"][0]["jeu"], o["site"]) | {
        "titre": f["source"].format(annee=f["annee"]),
        "producteur": o["producteur"],
    }
    return DOSSIER.figer_table(famille, [champs[i] for i in gardes], table, notice)


def _familles_ofgl() -> list[str]:
    return [c for c, x in _fiche()["familles"].items() if "jeux" in x]


def extraire(*noms: str) -> None:
    taches = {
        "communes": _extraire_communes,
        "groupements": _extraire_groupements,
        "operateurs": _extraire_operateurs,
        "hopitaux": _extraire_hopitaux,
        "ministeres": _extraire_ministeres,
        **{c: partial(_extraire_ofgl, c) for c in _familles_ofgl()},
    }
    faites = {n: taches[n]() for n in noms or taches}
    DOSSIER.ecrire_manifeste((DOSSIER.manifeste() if noms else {}) | faites)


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
    return _lues(ecrites), ecrites


def _lues(ecrites: list[dict]) -> list[dict]:
    calcules = [{"statut": "calcule"} if x.get("reste") else {} for x in ecrites]
    return [
        c | {k: v for k, v in x.items() if k not in ("colonne", "reste", "agregat")}
        for c, x in zip(calcules, ecrites, strict=True)
    ]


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


def _prevu() -> tuple[dict[str, str], dict[str, str], dict[tuple[str, str], dict[str, float]]]:
    """What the budget act says of each programme: its ministry, its mission, and for each title the share of each category.
    The title "" stands for all of them but staff, as the files that only tell staff apart do."""
    ministeres, missions, prevus = {}, {}, defaultdict(lambda: defaultdict(float))
    par_mission = defaultdict(lambda: defaultdict(float))
    for x in BUDGET.lire_table(_fiche()["familles"]["ministeres"]["execution"]["prevision"]):
        p, categorie, v = x["programme"], x["categorie"], _nombre(x["credit_de_paiement"])
        ministeres[p], missions[p] = ministere(x["ministere"], p), " ".join(x["libelle_mission"].split())
        par_mission[missions[p]][ministeres[p]] += v
        for titre in {categorie[0], "" if categorie[0] != "2" else "2"}:
            prevus[p, titre][categorie] += v
    # A programme created during the year goes to the ministry that runs most of its mission.
    chefs = {m: max(v, key=v.get) for m, v in par_mission.items()}
    chefs |= _fiche()["familles"]["ministeres"]["execution"]["missions"]
    parts = {
        k: {c: x / t for c, x in v.items()} for k, v in prevus.items() if (t := sum(v.values())) > 0 and min(v.values()) >= 0
    }
    return ministeres | {f"mission {m}": c for m, c in chefs.items()}, missions, parts


def _types(x: dict[str, str], parts: dict[tuple[str, str], dict[str, float]]) -> list[tuple[str, str, str, float]]:
    """The types of a row of the State's accounts: [name, group, status, share]."""
    f = _fiche()["familles"]["ministeres"]
    e = f["execution"]

    def nommer(categorie: str) -> tuple[str, str]:
        nature = CATEGORIES[categorie][0]
        return f["noms"].get(nature, nature), f["natures"].get(nature, "autres_depenses")

    if x["categorie"]:
        return [(*nommer(x["categorie"]), "publie", 1.0)]
    if x["budget"] in e["categories"]:
        nom, groupe = nommer(e["categories"][x["budget"]])
        return [(e["repris"]["calcule"].format(nature=nom), groupe, "calcule", 1.0)]
    prevues = {c: p for c, p in parts.get((x["programme"], x["titre"]), {}).items() if p}
    if not prevues:
        t = e["titres"][x["titre"]]
        return [(t["nom"], t["groupe"], t.get("statut", "publie"), 1.0)]
    statut = "calcule" if len(prevues) == 1 else "estime"
    noms = ((nommer(c), p) for c, p in prevues.items())
    return [(e["repris"][statut].format(nature=nom), groupe, statut, p) for (nom, groupe), p in noms]


def _ministeres() -> tuple[list[dict], list[list]]:
    noms, (ministeres, missions, parts) = _noms_ministeres(), _prevu()
    sommes: dict[str, dict[tuple, float]] = defaultdict(lambda: defaultdict(float))
    for x in DOSSIER.lire_table("ministeres"):
        p, v = x["programme"], float(x["montant"]) / 1e3
        mission = x["mission"] or missions[p]
        m = sommes[ministeres.get(p) or ministeres[f"mission {mission}"]]
        m["entre", x["budget"], "", "", "publie"] += v
        m["sort", x["nom"], mission, "programme", "publie"] += v
        for nom, groupe, statut, part in _types(x, parts):
            m["sort", nom, groupe, "nature", statut] += v * part
    cles = sorted({k for m in sommes.values() for k in m}, key=lambda k: (k[0], k[3], k[2], k[1], k[4]))
    lignes = [
        {"nom": BUDGETS.get(nom, nom), "cote": cote, "groupe": groupe, "lecture": lecture, "statut": statut,
         "ouvre": ["public", "S1311"] if cote == "entre" else None}
        for cote, nom, groupe, lecture, statut in cles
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


def _branches(famille: str) -> tuple[list[dict], list[list]]:
    """The branches of social security, or another scheme named in `noms`: a file names its lines itself, or its operations are named in `operations`."""
    cadre = _fiche()["familles"][famille]
    d = Dossier(Path(__file__).parent / "social")
    noms = cadre.get("noms") or {k: x["nom"] for k, x in d.toml("branches.toml")["acteurs"].items()}
    with open(d.racine / cadre["fichier"], encoding="utf-8") as f:
        ecrites = list(csv.DictReader(f))
    sommes = defaultdict(lambda: defaultdict(float))
    for x in ecrites:
        sort = x["de"] in noms
        sommes[x["de"] if sort else x["vers"]][
            "sort" if sort else "entre", x["detail"] or cadre["operations"][x["operation"]]
        ] += float(x["montant"]) * 1e3
    cles = sorted({k for m in sommes.values() for k in m})
    calcules = {nom: {"statut": "calcule"} for nom in cadre.get("calcules", [])}
    lignes = [{"nom": nom, "cote": cote} | calcules.get(nom, {}) for cote, nom in cles]
    lien = cadre.get("detail")  # a family that says more of the same members
    return lignes, [
        _membre(c, noms[c], [round(m.get(k, 0)) for k in cles], lien=f"{lien}:{c}" if lien else "") for c, m in sommes.items()
    ]


def _ofgl(famille: str, codes: dict[str, set[str]]) -> tuple[list[dict], list[list]]:
    """A family of local bodies. `codes` holds the members of the families read before, for the links to them."""
    o, f = _fiche()["ofgl"], _fiche()["familles"][famille]
    table = DOSSIER.lire_table(famille)
    ecrites = [x for x in o["lignes"] if table[0].get(x["colonne"]) is not None]
    presentes = {x["colonne"] for x in ecrites}
    ecrites = [x | {"reste": [c for c in x.get("reste", []) if c in presentes]} for x in ecrites]
    membres, petits = [], []
    # An authority may be known here by the first digits of the code it has in its own family.
    longs = {(lien, c[:9]): f"{lien}:{c}" for liens in {x["lien"] for x in table} for lien in liens.split() for c in codes[lien]}
    for x in table:
        montants = _montants(x, ecrites)
        if float(x["total_sort"] or 0) < o["seuil"]:
            petits.append(montants)
            continue
        lien = next((longs[k] for d in x["lien"].split() if (k := (d, x["code"])) in longs), "")
        code = lien.partition(":")[2] or x["code"]
        membres.append(_membre(code, x["nom"] + f.get("suffixe", ""), montants, x["lieu"], lien=lien))
    if petits:
        ensemble = [sum(v) for v in zip(*petits, strict=True)]
        membres.append(_membre("petits", o["petits"].format(n=f"{len(petits):,}".replace(",", " ")), ensemble))
    return _lues(ecrites), membres


LECTEURS = {
    "ministeres": _ministeres, "operateurs": _operateurs, "hopitaux": _hopitaux, "communes": _communes,
    "groupements": _groupements, "departements": lambda: _collectivites("departements"),
    "regions": lambda: _collectivites("regions"), 
}  # fmt: skip


def _sources() -> dict[str, dict]:
    sources = {k: _source("", x) for k, x in DOSSIER.manifeste().items()}
    prevision = _fiche()["familles"]["ministeres"]["execution"]["prevision"]
    sources["prevision"] = _source(
        "Projet de loi de finances pour 2025 : dépenses par destination", BUDGET.manifeste()[prevision]
    )
    for k, nom in (("departements", "départements"), ("regions", "régions")):
        sources[k] = _source(f"Balances comptables des {nom} en 2025", etage(k).manifeste()["balances"])
    return sources


def niveau_service() -> dict:
    f, sources, familles = _fiche(), _sources(), {}
    sources |= {c: x["source"] for c, x in f["familles"].items() if isinstance(x.get("source"), dict)}
    # A family copied from a report names its file; the others have a reader of their own.
    ecrites = {c: partial(_branches, c) for c, x in f["familles"].items() if "fichier" in x}
    lus = {c: lire() for c, lire in (LECTEURS | ecrites).items()}
    codes = {c: {m[0] for m in membres} for c, (_, membres) in lus.items()}
    for c in _familles_ofgl():
        lus[c] = _ofgl(c, codes)
        codes[c] = {m[0] for m in lus[c][1]}
    for code, x in f["familles"].items():  # in the order of the file
        lignes, membres = lus[code]
        defaut = {"statut": "prevu"} if x.get("prevu") else {}
        lignes = [{k: v for k, v in (defaut | li).items() if v and (k, v) != ("statut", "publie")} for li in lignes]
        familles[code] = {k: x[k] for k in ("nom", "annee", "note", "prevu", "annexe") if k in x} | {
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
        "defaut": f["defaut"],
        "mots": f["mots"],
        "familles": familles,
        "groupes": f["groupes"],
        "lectures": {"nature": {"nom": "Par type de dépense"}, "programme": {"nom": "Par programme"}},
        "sources": sources,
        "absents": [{"nom": nom, "raison": raison} for nom, raison in f["absents"].items()],
    }


if __name__ == "__main__":
    extraire(*sys.argv[1:])
    print({c: len(x["membres"]) for c, x in niveau_service()["familles"].items()})
