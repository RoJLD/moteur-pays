"""The circuit's baseline, read from a country's accounts, branches and taxes. Nothing is typed in."""

from functools import cache

from modules.branches.modele import Modele
from modules.circuit.modele import Economie
from modules.dette_publique.scenarios import charger_pack
from packs.ocde_branches import charger, pays_couverts
from packs.structure import PAYS, structure


def pays_possibles() -> list[str]:
    """Countries whose accounts split public spending finely enough. The United States do not publish cash benefits this way."""
    return sorted(c for c in set(pays_couverts()) & set(PAYS) if _detail_des_prestations(c))


def _detail_des_prestations(code: str) -> bool:
    s, a = structure(code), charger(code).annee
    return "D62" in s.natures()[a]["_T"] and "GF1005" in s.depenses()[a]


@cache
def lire_economie(code: str) -> Economie:
    if code not in pays_possibles():
        raise ValueError(f"{code}: no circuit yet, only for {', '.join(pays_possibles())}")
    m = Modele(charger(code))
    t, a, s = m.t, m.t.annee, structure(code)
    pib = charger_pack(code).charger().apu[a].pib
    flux = charger_pack(code).charger().flux[a]
    impots, fonctions, natures = s.impots()[a], s.depenses()[a], s.natures()[a]["_T"]
    contenus = {u: m.contenu(u) for u in t.demande}
    travaux = m.effet({"FZ": 1.0})  # public investment is mostly building
    importe = {u: c.importations / c.total for u, c in contenus.items()}
    taxe = {u: c.taxes / c.total for u, c in contenus.items()}
    investissement = t.demande_prix_payes["investissement"]
    logement, equipement = flux["S1M"].investissement, flux["S13"].investissement
    montants = {
        "menages": t.demande_prix_payes["menages"],
        "logement": logement,
        "entreprises": investissement - logement - equipement,
        "administrations": t.demande_prix_payes["administrations"],
        "equipement": equipement,
        "exportations": t.demande_prix_payes["exportations"],
    }
    importe_par_usage = {
        "menages": importe["menages"],
        "logement": travaux.importations,
        "entreprises": importe["investissement"],
        "administrations": importe["administrations"],
        "equipement": travaux.importations,
        "exportations": importe["exportations"],
    }
    # Inventories are the small part of demand that no use here holds: sizes are set so that the uses make up GDP.
    echelle = 1 / (sum(montants.values()) - sum(montants[u] * i for u, i in importe_par_usage.items()))
    chomage = s.tableau_de_bord()["chomage"][a]
    return Economie(
        pays=code,
        annee=a,
        uses={u: v * echelle for u, v in montants.items()},
        importe=importe_par_usage,
        taxe={
            "menages": taxe["menages"],
            "logement": taxe["investissement"],
            "entreprises": taxe["investissement"],
            "administrations": taxe["administrations"],
            "equipement": travaux.taxes,
            "exportations": taxe["exportations"],
        },
        remunerations=sum(c.salaires for c in t.comptes.values()) / pib,
        cotisations_employeurs=impots["T_2200"] / pib,
        prelevements_menages=(impots["T_1100"] + impots["T_2100"] + impots["T_2300"]) / pib,
        impot_societes=impots["T_1200"] / pib,
        prestations=natures["D62"] / pib,
        revenu_menages=flux["S1M"].revenu / pib,
        indemnisation=fonctions["GF1005"] / pib / chomage * 100,
    )
