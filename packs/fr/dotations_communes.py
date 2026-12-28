"""France's communes one by one: inhabitants, current receipts, and each part of the State's general operating grant.

python -m packs.fr.dotations_communes      # freeze them from the ministry of finance's open data
"""

from collections import defaultdict
from functools import cache
from pathlib import Path

from modules.dotations.repartition import Beneficiaire
from packs.commun import Dossier
from packs.fr.donnees_publiques import exporter, fiche

DOSSIER = Dossier(Path(__file__).parent / "dotations")
PREFIXE = "7411"


@cache
def fiche_niveau() -> dict:
    return DOSSIER.toml("niveau.toml")


def extraire() -> None:
    """One line a commune. A commune in one file only is kept: what is missing stays empty, never zero."""
    n = fiche_niveau()
    sorte_de = {c: s for s, x in n["sortes"].items() for c in x["comptes"]}
    montants: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    noms: dict[str, str] = {}
    ou = f'cbudg="1" and compte like "{PREFIXE}*"'
    champs = "ndept,insee,lbudg,compte"
    for x in exporter(n["jeu_comptes"], select=f"{champs},sum(obnetcre)-sum(obnetdeb) as m", group_by=champs, where=ou):
        code = x["ndept"] + x["insee"]
        montants[code][sorte_de[x["compte"]]] += float(x["m"] or 0)
        noms[code] = x["lbudg"].title()
    reperes = {}
    for x in exporter(n["jeu_reperes"], select="dep,icom,inom,pop1,prod"):
        code = x["dep"] + x["icom"]
        reperes[code] = (x["pop1"], x["prod"])
        noms.setdefault(code, x["inom"].title())
    lignes = [
        (
            code,
            noms[code],
            *reperes.get(code, ("", "")),
            *(round(montants[code][s]) if code in montants else "" for s in n["sortes"]),
        )
        for code in sorted(noms)
    ]
    notice = {"titre": "Dotation globale de fonctionnement par commune ; recettes en milliers d'euros"}
    notice |= {"source": [fiche(n[k])["source"] for k in ("jeu_comptes", "jeu_reperes")], "licence": fiche("")["licence"]}
    champs = ("code", "nom", "habitants", "recettes_milliers", *n["sortes"])
    DOSSIER.ecrire_manifeste({"communes": DOSSIER.figer_table("communes", champs, lignes, notice)})


def beneficiaires() -> list[Beneficiaire]:
    """Communes with inhabitants and receipts. The others are counted by `ecartes`."""
    sortes = fiche_niveau()["sortes"]
    return [
        Beneficiaire(
            x["code"], x["nom"], int(x["habitants"]), 1000 * float(x["recettes_milliers"]), {s: float(x[s] or 0) for s in sortes}
        )
        for x in DOSSIER.lire_table("communes")
        if _complet(x)
    ]


def _complet(x: dict[str, str]) -> bool:
    return bool(x["habitants"] and int(x["habitants"]) and x["recettes_milliers"] and float(x["recettes_milliers"]) > 0)


def ecartes() -> tuple[int, float]:
    """How many communes are left out for want of inhabitants or receipts, and the grant they get."""
    hors = [x for x in DOSSIER.lire_table("communes") if not _complet(x)]
    return len(hors), sum(float(x[s] or 0) for x in hors for s in fiche_niveau()["sortes"])


def total_publie() -> dict[str, float]:
    """The same grant in the accounts `packs/fr/local` froze for all communes together, by kind."""
    comptes: dict[str, float] = defaultdict(float)
    for x in Dossier(Path(__file__).parent / "local").lire_table("balances"):
        if x["categ"] in ("Commune", "PARIS"):
            comptes[x["compte"]] += float(x["c"] or 0) - float(x["d"] or 0)
    return {s: sum(comptes[c] for c in v["comptes"]) for s, v in fiche_niveau()["sortes"].items()}


if __name__ == "__main__":
    extraire()
    n, m = ecartes()
    print(f"{len(beneficiaires())} communes lues ; {n} écartées, qui reçoivent {m / 1e6:.1f} millions")
