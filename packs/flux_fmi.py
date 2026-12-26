"""Who pays what to whom inside and around government, for a country read from the IMF: same ledger as `flux_publics.py`.

`python -m packs.flux_fmi` refreshes every country's extract, `packs/<code>/flux/extraits/`.

The IMF's headings are close to those of the national accounts, not the same: each is filed here under the operation it
resembles most. Two differences matter. What the government manual calls expenditure leaves out the wear of buildings and
counts what is invested instead, as the national accounts do. And the source says how much each level pays to or receives
from "other levels" without naming them, so those amounts go through government as a whole (S13).
"""

import sys
from functools import cache
from pathlib import Path

from packs.commun import Dossier
from packs.fmi import statistiques
from socle.grand_livre import NON_PUBLIE, Ecriture, Jeu

ICI = Path(__file__).parent
PAYS = {"br": "BR"}
NIVEAUX = ("S1311", "S1312", "S1313")
NOM = "Comptes nationaux des administrations"
MENAGES, ETRANGER, ADMINISTRATIONS = "S1M", "RDM", "S13"
INTERNE = "Entre administrations, sans dire laquelle"

# Heading, operation, other party, the source's words. Together they make up total spending, then total revenue.
DEPENSES = (
    ("W0_S1_G21", "D1", MENAGES, None),
    ("W0_S1_G22", "P2", NON_PUBLIE, None),
    ("W1_S1_G24", "D41", ETRANGER, None),
    ("W2_S1W_G24", "D41", NON_PUBLIE, None),
    ("W2_S13_G24", "D41", ADMINISTRATIONS, INTERNE),
    ("W0_S1_G25", "D3", NON_PUBLIE, None),
    ("W1_S13_G26", "D74", ETRANGER, "Dons à des États"),
    ("1A_S1_G26", "D74", ETRANGER, "Organisations internationales"),
    ("W2_S13_G26", "D73", ADMINISTRATIONS, INTERNE),
    ("W0_S1_G271", "D62", MENAGES, "Assurance sociale, dont retraites"),
    ("W0_S1_G272", "D62", MENAGES, "Aide sociale"),
    ("W0_S1_G273", "D62", MENAGES, "Prestations aux agents et à leurs familles"),
    ("W0_S1_G281", "D4", NON_PUBLIE, None),
    ("W0_S1_G2821", "D75", NON_PUBLIE, None),
    ("W00_S1W_G2822", "D9", NON_PUBLIE, None),
    ("W0_S1_G283", "D71", NON_PUBLIE, None),
    ("G31_NG", "P5", NON_PUBLIE, "Dont terrains"),
)
RECETTES = (
    ("W0_S1_G1111", "D51M", MENAGES, None),
    ("W0_S1_G1112", "D51O", NON_PUBLIE, None),
    ("W0_S1_G1113", "D5", NON_PUBLIE, "Impôts sur le revenu, sans dire de qui"),
    ("W0_S1_G112", "D29", NON_PUBLIE, "Impôts sur les salaires"),
    ("W0_S1_G113", "D5", NON_PUBLIE, "Impôts sur le patrimoine, successions comprises"),
    ("W0_S1_G11411", "D211", NON_PUBLIE, None),
    ("W0_S1_G114-", "D2", NON_PUBLIE, "Autres impôts sur les biens et services"),
    ("W0_S1_G115", "D2", NON_PUBLIE, "Droits de douane"),
    ("W0_S1_G116", "D2", NON_PUBLIE, "Autres impôts"),
    ("W0_S1_G12", "D61", MENAGES, None),
    ("W1_S13_G13", "D74", ETRANGER, "Dons d'États"),
    ("1A_S1_G13", "D74", ETRANGER, "Organisations internationales"),
    ("W2_S13_G13", "D73", ADMINISTRATIONS, INTERNE),
    ("W2_S13_G1411", "D41", ADMINISTRATIONS, INTERNE),
    ("W0_S1_G1411-", "D41", NON_PUBLIE, None),
    ("W0_S1_G141-", "D4", NON_PUBLIE, "Dividendes et redevances"),
    ("W0_S1_G142", "P11", NON_PUBLIE, None),
    ("W0_S1_G143", "D75", NON_PUBLIE, "Amendes et pénalités"),
    ("W0_S1_G1441", "D75", NON_PUBLIE, "Autres transferts"),
    ("W00_S1W_G1442", "D9", NON_PUBLIE, None),
    ("W0_S1_G145", "D71", NON_PUBLIE, None),
)
# A heading ending with a dash is what is left of it once these, already written on their own, are taken away.
RESTES = {
    "W0_S1_G114-": ("W0_S1_G114", ("W0_S1_G11411",)),
    "W0_S1_G1411-": ("W0_S1_G1411", ("W2_S13_G1411",)),
    "W0_S1_G141-": ("W0_S1_G141", ("W0_S1_G1411",)),
}
TOTAUX = {"D": "G2M", "C": "G1"}


def dossier(code: str) -> Dossier:
    return Dossier(ICI / code / "flux")


@cache
def _valeurs(code: str) -> dict[tuple[int, str, str], float]:
    """(year, level, heading) -> amount, in millions."""
    v: dict[tuple[int, str, str], float] = {}
    for x in dossier(code).lire("administrations"):
        cle = dict(morceau.split("=", 1) for morceau in x["cle"].split(";"))
        # The table of balances writes G1__Z where the detailed ones write W0_S1_G1.
        v[x["annee"], cle["REF_SECTOR"], cle["CLASSIFICATION"].removesuffix("__Z")] = x["valeur"] * 1e3
    return v


@cache
def charger(code: str) -> Jeu:
    v, ecritures = _valeurs(code), []
    for annee in sorted({k[0] for k in v}):
        for niveau in NIVEAUX:
            for sens, postes in (("D", DEPENSES), ("C", RECETTES)):
                for poste, operation, partie, detail in postes:
                    large, retires = RESTES.get(poste, (poste, ()))
                    montant = v.get((annee, niveau, large), 0.0) - sum(v.get((annee, niveau, r), 0.0) for r in retires)
                    if abs(montant) >= 1e-3:
                        bouts = (niveau, partie) if sens == "D" else (partie, niveau)
                        ecritures.append(Ecriture(annee, *bouts, operation, round(montant, 3), detail=detail))
    return Jeu(NOM, "FMI, statistiques de finances publiques par niveau d'administration", "execute", ecritures)


def totaux_publies(code: str) -> dict[tuple[int, str, str], float]:
    """(year, level or S13, C or D) -> total revenue or spending as published."""
    sens = {poste: s for s, poste in TOTAUX.items()}
    return {(a, s, sens[poste]): x for (a, s, poste), x in _valeurs(code).items() if poste in sens}


def main(codes: list[str]) -> None:
    postes = {p for p, *_ in DEPENSES + RECETTES} | {x for large, retires in RESTES.values() for x in (large, *retires)}
    demandes = {
        "GFSMAB": ("S13", {"G1__Z", "G2M__Z", "G31_NG"}),
        "GFSE": (None, {p for p, *_ in DEPENSES if p != "G31_NG"}),
        "GFSR": (None, {p for p in postes if "_G1" in p and not p.endswith("-")}),
    }
    for code in codes or PAYS:
        d, observations, fiches = dossier(code), [], []
        d.racine.mkdir(exist_ok=True)
        for jeu, (ensemble, classes) in demandes.items():
            secteurs = NIVEAUX + ((ensemble,) if ensemble else ())
            lignes, fiche = statistiques(
                jeu, "", PAYS[code], {"REF_SECTOR": secteurs, "CLASSIFICATION": sorted(classes)}, debut="2015"
            )
            observations += lignes
            fiches.append(fiche)
        fiche = fiches[0] | {
            "titre": "Recettes et dépenses de chaque niveau d'administration, annuel",
            "source": fiches[0]["source"].replace("jeu GFSMAB", "jeux " + ", ".join(demandes)),
            "url": " ".join(f["url"] for f in fiches),
        }
        fiche = d.figer("administrations", observations, fiche)
        d.ecrire_manifeste({"administrations": fiche})
        print(f"{code}: {fiche['observations']} observations")


if __name__ == "__main__":
    main(sys.argv[1:])
