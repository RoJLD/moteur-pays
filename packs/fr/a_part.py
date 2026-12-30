"""What the map of flows shows beside its flows: tax breaks, grants to associations, fraud, gaps between two sources.

`python -m packs.fr.a_part` downloads the extracts into `packs/fr/a_part/extraits/`. Their names, words and rules are in
`a_part/a_part.toml`; `ecran/panneaux.py` turns them into tables. Nothing here is added to a flow.
"""

import re
from collections import defaultdict
from functools import cache
from pathlib import Path

from packs.commun import Dossier
from packs.fr.donnees_publiques import SITE, exporter, fiche, lire_csv, telecharger
from packs.ocde import PackOCDE, table

DOSSIER = Dossier(Path(__file__).parent / "a_part")
PAYS = "FRA"
FINANCES = "Ministère de l'Économie et des Finances"


@cache
def reglages() -> dict:
    return DOSSIER.toml("a_part.toml")


def _net(texte: str | None) -> str:
    return " ".join((texte or "").split())


def _extraire_niches() -> dict:
    p = reglages()["panneaux"]["niches"]
    jeu, piece = (p[k].format(annee=p["annee"]) for k in ("jeu", "piece"))
    lignes = lire_csv(telecharger(f"{SITE}/api/explore/v2.1/catalog/datasets/{jeu}/attachments/{piece}"))
    table_ = sorted(tuple(_net(x[c]) for c in p["champs"].values()) for x in lignes)
    return DOSSIER.figer_table("niches", p["champs"], table_, _notice(p, jeu))


def _extraire_associations() -> dict:
    """One row for each association and programme. Those under the threshold are added up by programme, with their number."""
    p = reglages()["panneaux"]["associations"]
    sommes: dict[tuple, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    noms: dict[tuple, str] = {}
    for x in exporter(p["jeu"], select="programme,siren,denomination,montant"):
        nom, siren = _net(x["denomination"]), _net(x["siren"])
        cle = (siren, "") if re.fullmatch(r"\d{9}", siren) else ("", nom)
        noms.setdefault(cle, nom)
        sommes[cle][x["programme"]] += float(x["montant"] or 0)
    grandes, petites, nombre = [], defaultdict(float), 0
    for cle, programmes in sommes.items():
        if sum(programmes.values()) >= p["seuil"]:
            grandes += [(cle[0], noms[cle], c, f"{v:.2f}", "1") for c, v in programmes.items()]
        else:
            nombre += 1
            for c, v in programmes.items():
                petites[c] += v
    # The number of small ones is written on their first row: one of them may be paid by several programmes.
    reste = [("", "", c, f"{v:.2f}", str(nombre if i == 0 else 0)) for i, (c, v) in enumerate(sorted(petites.items()))]
    champs = ("siren", "nom", "programme", "montant", "nombre")
    return DOSSIER.figer_table("associations", champs, sorted(grandes) + reste, _notice(p, p["jeu"]))


def _notice(p: dict, jeu: str) -> dict:
    return fiche(jeu) | {"titre": p["titre_source"].format(annee=p["annee"]), "producteur": FINANCES}


def _extraire_reste_du_monde() -> dict:
    e = reglages()["panneaux"]["ecarts"]
    operations = "+".join(sorted({x["comptes"][1] for x in e["lignes"].values()}))
    t = e["table"]
    tables = {"reste_du_monde": (t["titre"], t["jeu"], t["cle"].format(operations=operations))}
    observations, x = table("reste_du_monde", PAYS, t["debut"], tables)
    return DOSSIER.figer("reste_du_monde", [y for y in observations if y[2]], x)


def extraire() -> None:
    fiches = {
        "niches": _extraire_niches(),
        "associations": _extraire_associations(),
        "reste_du_monde": _extraire_reste_du_monde(),
    }
    DOSSIER.ecrire_manifeste(fiches)
    for nom, x in fiches.items():
        print(f"{nom}: {x['observations']} rows")


@cache
def reste_du_monde() -> dict[tuple[int, str, str], float]:
    """(year, C received or D paid by the rest of the world, operation) -> billions of euros."""
    v: dict[tuple, float] = {}
    for x in PackOCDE(DOSSIER.racine, PAYS, {}).lire("reste_du_monde"):
        cle = x["annee"], x["ACCOUNTING_ENTRY"], x["TRANSACTION"]
        if v.setdefault(cle, x["valeur"] / 1e3) != x["valeur"] / 1e3:
            raise ValueError(f"reste_du_monde: several values for {cle}")
    return v


if __name__ == "__main__":
    extraire()
