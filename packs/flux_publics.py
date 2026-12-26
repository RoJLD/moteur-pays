"""Who pays what to whom inside and around government, for any OECD country, from the accounts of each level.

`python -m packs.flux_publics` refreshes every country's extract, `packs/<code>/flux/extraits/`.

The source publishes every amount received or paid by the central government, the local ones and social security. It names
the other party only for transfers between them. Elsewhere, the party is given here when the operation leaves no doubt
(wages and benefits go to households, international cooperation goes abroad), and left as not published when it does.
"""

import sys
from collections import defaultdict
from functools import cache
from pathlib import Path

from packs import flux_fmi
from packs.commun import Dossier
from packs.ocde import PackOCDE, table
from socle.grand_livre import NON_PUBLIE, Ecriture, Jeu

ICI = Path(__file__).parent
PAYS = {"de": "DEU", "fr": "FRA", "it": "ITA", "jp": "JPN", "kr": "KOR", "us": "USA"}
DECRITS = (*PAYS, *flux_fmi.PAYS)  # those read from the IMF are in `flux_fmi.py`, and `charger` serves both
SOUS_SECTEURS = ("S1311", "S1312", "S1313", "S1314")
NOM = "Comptes nationaux des administrations"
ECART = "Écart entre ce que déclarent les payeurs et les receveurs"
MENAGES, ETRANGER = "S1M", "RDM"

# For each operation that makes up total spending: the finer operations kept when published, and who is paid.
DEPENSES = {
    "D1": ((), MENAGES), "P2": ((), NON_PUBLIE), "P5": ((), NON_PUBLIE), "NP": ((), NON_PUBLIE), "D29": ((), NON_PUBLIE),
    "D3": ((), NON_PUBLIE), "D4": (("D41",), NON_PUBLIE), "D5": ((), NON_PUBLIE), "D62": ((), MENAGES),
    "D632": ((), MENAGES), "D7": (("D71", "D73", "D74", "D75", "D76"), NON_PUBLIE), "D8": ((), NON_PUBLIE),
    "D9": ((), NON_PUBLIE),
}  # fmt: skip
# The same for total revenue. Employers' contributions go through households, as in the national accounts.
RECETTES = {
    "P1O": (("P11", "P12", "P131"), NON_PUBLIE), "D2": (("D211", "D29"), NON_PUBLIE), "D39": ((), NON_PUBLIE),
    "D4": (("D41",), NON_PUBLIE), "D5": (("D51M", "D51O"), NON_PUBLIE), "D61": (("D611", "D613"), MENAGES),
    "D7": (("D71", "D73", "D74", "D75", "D76"), NON_PUBLIE), "D9": ((), NON_PUBLIE),
}  # fmt: skip
CONTREPARTIES = {"D51M": MENAGES, "D611": MENAGES, "D613": MENAGES, "D74": ETRANGER, "D76": ETRANGER}
# The operation that transfers between levels of government belong to, by the wider one they are published under.
# Property income between them is interest: nothing else is owed between French administrations.
ENTRE_ADMINISTRATIONS = {"D4": "D41", "D7": "D73", "D9": "D9"}
OPERATIONS = sorted({c for table in (DEPENSES, RECETTES) for op, (fines, _) in table.items() for c in (op, *fines)})
TABLES = {
    "administrations": (
        "Recettes et dépenses de chaque niveau d'administration, et transferts entre eux, annuel",
        "OECD.SDD.NAD,DSD_NASEC10@DF_TABLE12,1.1",
        f"A.{{pays}}.S13+{'+'.join(SOUS_SECTEURS)}..C+D.{'+'.join(OPERATIONS)}+OTE+OTR...XDC....",
    )
}


def dossier(code: str) -> Dossier:
    return Dossier(ICI / code / "flux")


def _valeurs(code: str) -> dict[tuple, float]:
    """(year, level, other level or None, C received or D paid, operation) -> amount."""
    v: dict[tuple, float] = {}
    for x in PackOCDE(ICI / code / "flux", PAYS[code], {}).lire("administrations"):
        if x["valeur"] is None:
            continue
        cle = (x["annee"], x["SECTOR"], x.get("COUNTERPART_SECTOR"), x["ACCOUNTING_ENTRY"], x["TRANSACTION"])
        if v.setdefault(cle, x["valeur"]) != x["valeur"]:
            raise ValueError(f"{code}: several values for {cle}")
    return v


@cache
def charger(code: str) -> Jeu:
    if code in flux_fmi.PAYS:
        return flux_fmi.charger(code)
    v = _valeurs(code)
    ecritures = []

    def ecrire(annee, de, vers, operation, montant, detail=None):
        if abs(montant) >= 1e-3:
            ecritures.append(Ecriture(annee, de, vers, operation, round(montant, 3), detail=detail))

    for annee in sorted({k[0] for k in v}):
        verses: dict[tuple, float] = defaultdict(float)  # between levels: (level, C or D, wider operation) -> amount
        for large, operation in ENTRE_ADMINISTRATIONS.items():
            for de in SOUS_SECTEURS:
                for vers in SOUS_SECTEURS:
                    montant = v.get((annee, de, vers, "D", large), 0.0)
                    verses[de, "D", large] += montant
                    verses[vers, "C", large] += montant
                    ecrire(annee, de, vers, operation, montant)
        for niveau in SOUS_SECTEURS:
            for sens, postes in (("D", DEPENSES), ("C", RECETTES)):
                for large, (fines, partie) in postes.items():
                    total = v.get((annee, niveau, None, sens, large), 0.0)
                    entre, operation = verses[niveau, sens, large], ENTRE_ADMINISTRATIONS.get(large)
                    reste = total - entre
                    for fine in fines:
                        montant = v.get((annee, niveau, None, sens, fine))
                        if montant is None:
                            continue
                        if fine == operation:
                            montant -= entre
                        reste -= montant
                        # What is left of the transfers between administrations is a disagreement between them.
                        autre = "S13" if fine == "D73" else CONTREPARTIES.get(fine, partie)
                        bouts = (niveau, autre) if sens == "D" else (autre, niveau)
                        ecrire(annee, *bouts, fine, montant, ECART if fine == "D73" else None)
                    ecrire(annee, *((niveau, partie) if sens == "D" else (partie, niveau)), large, reste)
    return Jeu(NOM, "OCDE, comptes annuels des administrations par sous-secteur", "execute", ecritures)


def totaux_publies(code: str) -> dict[tuple[int, str, str], float]:
    """(year, level or S13, C or D) -> total revenue or spending as published."""
    if code in flux_fmi.PAYS:
        return flux_fmi.totaux_publies(code)
    noms = {("C", "OTR"), ("D", "OTE")}
    return {(a, s, sens): x for (a, s, autre, sens, op), x in _valeurs(code).items() if autre is None and (sens, op) in noms}


@cache
def raccords(code: str) -> list[dict]:
    """The ledger's totals beside the published ones: for each level, then for all of them without what they pay each other."""
    jeu, lignes = charger(code), []
    for (annee, secteur, sens), publie in sorted(totaux_publies(code).items()):
        niveaux = set(SOUS_SECTEURS) | {"S13"} if secteur == "S13" else {secteur}
        flux = (jeu.recettes if sens == "C" else jeu.depenses)(niveaux, annee)
        obtenu = sum(x.montant for x in flux)
        lignes.append({"annee": annee, "secteur": secteur, "sens": sens, "publie": publie, "obtenu": obtenu})
    return lignes


def main(codes: list[str]) -> None:
    for code in codes or PAYS:
        d = dossier(code)
        d.racine.mkdir(exist_ok=True)
        fiche = d.figer("administrations", *table("administrations", PAYS[code], "2015", TABLES))
        d.ecrire_manifeste({"administrations": fiche})
        print(f"{code}: {fiche['observations']} observations")


if __name__ == "__main__":
    main(sys.argv[1:])
