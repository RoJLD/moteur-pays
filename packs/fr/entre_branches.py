"""Who sells to whom in France, one branch of activity at a time.

`python -m packs.fr.entre_branches` downloads Insee's symmetric table into `packs/fr/entre_branches/extraits/`.
`niveau_branche()` turns it into a level of the map with one member for each branch, in the format of `packs/fr/un_service.py`.
The sheets, the buyers and every name are in `entre_branches/entre_branches.toml`; the branches' names are in `socle/branches.py`.
"""

import io
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from functools import cache
from pathlib import Path

from packs.commun import Dossier
from packs.fr.donnees_publiques import telecharger
from packs.fr.un_service import _membre
from socle.branches import BRANCHES

DOSSIER = Dossier(Path(__file__).parent / "entre_branches")
MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
FAMILLE = "activites"


@cache
def _fiche() -> dict:
    return DOSSIER.toml("entre_branches.toml")


# The workbook


def _colonne(lettres: str) -> int:
    n = 0
    for c in lettres:
        n = 26 * n + ord(c) - 64
    return n


def feuilles(octets: bytes) -> dict[str, list[dict[int, str]]]:
    """Each sheet by its name: its rows, as {column: text}."""
    with zipfile.ZipFile(io.BytesIO(octets)) as z:
        textes = ["".join(t.text or "" for t in s.iter(f"{MAIN}t")) for s in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        cibles = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        sortie = {}
        for f in ET.fromstring(z.read("xl/workbook.xml")).iter(f"{MAIN}sheet"):
            lignes = []
            for rang in ET.fromstring(z.read("xl/" + cibles[f.get(f"{REL}id")].removeprefix("/xl/"))).iter(f"{MAIN}row"):
                ligne = {}
                for c in rang:
                    if (v := c.find(f"{MAIN}v")) is not None and v.text:
                        texte = textes[int(v.text)] if c.get("t") == "s" else v.text
                        ligne[_colonne(re.match("[A-Z]+", c.get("r"))[0])] = " ".join(texte.split())
                lignes.append(ligne)
            sortie[f.get("name")] = lignes
    return sortie


def lire_tableau(lignes: list[dict[int, str]], clients: dict[str, str]) -> tuple[dict, dict]:
    """One sheet: {(product, buyer): amount}, and {branch: its output} when the sheet gives it."""
    rang = next(i for i, x in enumerate(lignes) if list(x.values()).count("BRANCHES"))
    entetes = lignes[rang - 1] | lignes[rang]
    debut = next(c for c, t in lignes[rang - 1].items() if t.startswith("Consommation intermédiaire"))
    acheteurs = {c: t for c, t in lignes[rang].items() if c >= debut and t in BRANCHES}
    for code, prefixe in clients.items():
        trouvees = [c for c, t in entetes.items() if c > max(acheteurs) and t.startswith(prefixe)]
        if len(trouvees) != 1:
            raise ValueError(f"{prefixe}: {len(trouvees)} columns, one expected")
        acheteurs[trouvees[0]] = code
    ventes, production = {}, {}
    for ligne in lignes[rang + 1 :]:
        codes = set(ligne.values()) & set(BRANCHES)
        if codes:
            (produit,) = codes
            for c, acheteur in acheteurs.items():
                ventes[produit, acheteur] = float(ligne.get(c, 0))
        elif "TOTAL" in ligne.values():
            production = {t: float(ligne[c]) for c, t in lignes[rang].items() if c < debut and t in BRANCHES}
            break
    if {p for p, _ in ventes} != set(acheteurs.values()) - set(clients):
        raise ValueError("the products are not those of the branches")
    return ventes, production


def extraire() -> None:
    f = _fiche()
    url = f["fichier"].format(annee=f["annee"])
    classeur, rangs = feuilles(telecharger(url)), []
    clients = {c: x["colonne"] for c, x in f["clients"].items()}
    for part, nom in f["feuilles"].items():
        ventes, production = lire_tableau(next(v for k, v in classeur.items() if k.startswith(nom)), clients)
        rangs += [(part, p, a, f"{v:.1f}") for (p, a), v in ventes.items() if v]
        rangs += [("production", "", b, f"{v:.1f}") for b, v in production.items() if v]
    notice = {
        "titre": f["titre_source"].format(annee=f["annee"]), "source": f["page"], "producteur": "Insee",
        "licence": "Licence Ouverte 2.0 : https://www.insee.fr/fr/information/2008466", "fichier": url,
    }  # fmt: skip
    x = DOSSIER.figer_table("tableau", ("part", "vendeur", "acheteur", "montant"), sorted(rangs), notice)
    DOSSIER.ecrire_manifeste({"tableau": x})
    print(f"tableau: {x['observations']} rows")


# The level


@cache
def tableau() -> dict[tuple[str, str, str], float]:
    """(made in "france" or "etranger", or "production"; the product; the buyer) -> thousands of euros."""
    return {(x["part"], x["vendeur"], x["acheteur"]): float(x["montant"]) * 1e3 for x in DOSSIER.lire_table("tableau")}


def niveau_branche() -> dict:
    f, v = _fiche(), tableau()
    branches = [b for b in BRANCHES if ("production", "", b) in v]
    cles, lignes = [], []

    def ligne(cle: tuple, x: dict, **champs) -> None:
        cles.append(cle)
        lignes.append({k: y for k, y in x.items() if k != "colonne"} | champs)

    for code, x in f["clients"].items():
        ligne(("france", None, code), x, cote="entre")
    for b in branches:
        ligne(("france", None, b), {"nom": BRANCHES[b]}, cote="entre", groupe="clients", ouvre=["branche", f"{FAMILLE}:{b}"])
    ligne(("hors_specialite",), f["lignes"]["hors_specialite"], cote="entre", statut="calcule")
    for part in f["feuilles"]:
        for b in branches:
            lien = {"ouvre": ["branche", f"{FAMILLE}:{b}"]} if part == "france" else {}
            ligne((part, b, None), {"nom": BRANCHES[b]}, cote="sort", groupe=part, **lien)
    ligne(("reste",), f["lignes"]["reste"], cote="sort", statut="calcule")

    ventes, achats = defaultdict(float), defaultdict(float)
    for (part, vendeur, acheteur), montant in v.items():
        if part == "france":
            ventes[vendeur] += montant
        if part != "production":
            achats[acheteur] += montant
    membres = []
    for b in branches:
        production = v["production", "", b]
        calcules = {("hors_specialite",): production - ventes[b], ("reste",): production - achats[b]}
        montants = [
            calcules[c] if c in calcules else v.get((c[0], c[1] or b, c[2] or b), 0.0)
            for c in cles
        ]  # fmt: skip
        membres.append(_membre(b, BRANCHES[b], [round(m) for m in montants]))
    x = DOSSIER.manifeste()["tableau"]
    return {
        "titre": f["titre"],
        "defaut": f["defaut"],
        "mots": f["mots"],
        "familles": {
            FAMILLE: {
                "nom": f["nom"],
                "annee": f["annee"],
                "note": f["note"],
                "source": "tableau",
                "net": True,
                "lignes": lignes,
                "membres": membres,
            }
        },
        "groupes": f["groupes"],
        "lectures": {},
        "sources": {
            "tableau": {"titre": x["titre"], "producteur": x["producteur"], "url": x["source"], "extrait_le": x["extrait_le"]}
        },
        "absents": [{"nom": nom, "raison": raison} for nom, raison in f["absents"].items()],
    }


if __name__ == "__main__":
    extraire()
