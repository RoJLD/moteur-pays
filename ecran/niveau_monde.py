"""The first level of the map of France's money flows: everything that comes into the country and everything that leaves it.

`niveau_monde()` gives the shape every level of the map shares (nodes in three columns, flows by year, sources, what is not
published), and `details` for the panels only this level has. Amounts are in billions of euros and always positive: a
placement taken back shows as money going the other way.

`statut` says how far to trust a flow: "publie" as published, "calcule" from published figures only, "estime" when a
published total is shared out with the shares of another source, "inconnu" when no source explains it.
"""

from collections import defaultdict
from functools import cache

from modules.dette_publique.scenarios import charger_pack
from packs import flux_publics
from packs.fr.exterieur import DOSSIER, MONDE
from packs.monde.donnees import DOSSIER as DOSSIER_MONDE

PUBLIC, PRIVE = "S13", "hors_S13"
ANNEES = range(2015, 2026)
Z = "_Z._Z._Z"
SENS = {"C": "e", "D": "s"}  # what comes in, what goes out: the first letter of a node's code
TOUT = "tout"  # the reading that shows placements; without them, what comes in and goes out does not balance
SEUIL = 5e-4  # half a million euros: below, a flow is a rounding

# Groups of goods, from the CPA codes of the trade table. What is in none of them is "other goods".
PRODUITS = {
    "avions": ("Avions, navires, trains", ("C30",)),
    "autos": ("Automobiles et pièces", ("C29",)),
    "alimentaire": ("Agriculture et alimentation", ("A", "C10T12")),
    "chimie": ("Chimie, parfums, plastiques", ("C20", "C22")),
    "pharmacie": ("Médicaments", ("C21",)),
    "machines": ("Machines, électronique, appareils", ("C26", "C27", "C28")),
    "energie": ("Pétrole, gaz, carburants, électricité", ("B", "C19", "D")),
    "metaux": ("Métaux", ("C24_25",)),
    "textile": ("Vêtements, cuir, textile", ("C13T15",)),
}
POSTES_SERVICES = {
    "tourisme": ("Tourisme et voyages", ("SD",)),
    "transport": ("Transport", ("SC",)),
    "entreprises": ("Conseil, recherche, services aux entreprises", ("SJ",)),
    "finance": ("Banque et assurance", ("SF", "SG")),
    "numerique": ("Informatique et télécoms", ("SI",)),
    "licences": ("Licences, brevets, marques", ("SH",)),
    "autres_services": ("Autres services", ("SA", "SB", "SE", "SK", "SL", "SN")),
}
CATEGORIES = {
    "D": "Investissements directs (filiales, usines, immobilier)",
    "P": "Actions et obligations",
    "O": "Prêts, dépôts, crédits",
}


@cache
def _balance() -> dict[tuple[str, int], float]:
    """Yearly amounts in billions of euros, for the years whose four quarters are out."""
    trimestres: dict[tuple[str, int], list[float]] = defaultdict(list)
    for x in DOSSIER.lire("balance"):
        if x["valeur"] is not None:
            trimestres[".".join(x["cle"].split(".")[5:13]), x["annee"]].append(x["valeur"])
    return {k: sum(v) / 1e3 for k, v in trimestres.items() if len(v) == 4}


def poste(cle: str, annee: int) -> float:
    return _balance()[cle, annee]


def _courant(sens: str, item: str, annee: int, secteur: str = "S1") -> float:
    return poste(f"{secteur}.S1.T.{sens}.{item}.{Z}", annee)


def _revenu(sens: str, categorie: str, annee: int) -> float:
    return poste(f"S1.S1.T.{sens}.D4P.{categorie}.F._Z", annee)


def _public(annee: int, operation: str, sens: str) -> float:
    """The same figure as the level of public money: what the national accounts have government pay abroad or receive."""
    autre = "vers" if sens == "D" else "de"
    return sum(
        x.montant
        for x in flux_publics.charger("fr").ecritures
        if x.annee == annee and x.operation == operation and getattr(x, autre) == flux_publics.ETRANGER
    ) / 1e3  # fmt: skip


@cache
def _parts_produits() -> dict[tuple[str, int], dict[str, float]]:
    """Share of each group in the goods sold (C) and bought (D)."""
    valeurs: dict[tuple[str, int], dict[str, float]] = defaultdict(dict)
    for x in DOSSIER.lire_table("biens_produits"):
        sens = "D" if x["REF_AREA"] == MONDE else "C"
        valeurs[sens, int(x["TIME_PERIOD"])][x["PRODUCT_CPA"].removeprefix("CPA_2_1_")] = float(x["OBS_VALUE"])
    parts = {}
    for cle, v in valeurs.items():
        groupes = {g: sum(v[c] for c in codes) / v["_T"] for g, (_, codes) in PRODUITS.items()}
        parts[cle] = {**groupes, "autres_biens": 1 - sum(groupes.values())}
    return parts


def _flux(annee: int) -> list[list]:
    """[from, to, operation, amount, status, source] for one year."""
    lignes: list[list] = []

    def ecrire(sens: str, noeud: str, acteur: str, operation: str, montant: float, statut: str = "publie", source: str = "bdp"):
        if abs(montant) < SEUIL:
            return
        code = f"{SENS[sens]}_{noeud}"
        if montant < 0:  # money taken back goes the other way
            sens = "D" if sens == "C" else "C"
            code = f"{SENS[sens]}_retrait_{noeud}"
        bouts = (code, acteur) if sens == "C" else (acteur, code)
        lignes.append([*bouts, operation, round(abs(montant), 4), statut, source])

    for s in "CD":
        for groupe, part in _parts_produits()[s, annee].items():
            ecrire(s, groupe, PRIVE, "P6" if s == "C" else "P7", part * _courant(s, "G1", annee), "estime", "bdp+biens")
        if s == "C":
            ecrire(s, "negoce", PRIVE, "P6", _courant(s, "G2", annee))
        for groupe, (_, codes) in POSTES_SERVICES.items():
            statut = "calcule" if len(codes) > 1 else "publie"
            ecrire(s, groupe, PRIVE, "P6" if s == "C" else "P7", sum(_courant(s, c, annee) for c in codes), statut)
        ecrire(s, "travail", PRIVE, "D1", _courant(s, "D1", annee))
        ecrire(s, "union_production", PRIVE, "D3" if s == "C" else "D2", _courant(s, "D4O", annee))
        # Interest paid or received by government is on securities, but for a small part the source does not split.
        interets = poste(f"S13.S1.T.{s}.D4P._T.F._Z", annee)
        ecrire(s, "interets_publics", PUBLIC, "D41", interets)
        ecrire(s, "revenus_directs", PRIVE, "D4", _revenu(s, "D", annee))
        reserves = poste("S121.S1.T.C.D4P.R.F._Z", annee) if s == "C" else 0.0
        ecrire(s, "revenus_autres", PRIVE, "D4", _revenu(s, "O", annee) + reserves, "calcule" if reserves else "publie")
        ecrire(s, "revenus_titres", PRIVE, "D4", _revenu(s, "P", annee) - interets, "calcule")

        transferts, publics = _courant(s, "IN2", annee), _courant(s, "IN2", annee, "S13")
        migrants = _courant(s, "D752W", annee, "S1W")
        ecrire(s, "envois_familles", PRIVE, "D75", migrants)
        ecrire(s, "transferts_prives", PRIVE, "D7", transferts - publics - migrants, "calcule")
        cooperation = _courant(s, "D74", annee, "S13")
        if s == "D":
            contribution = _public(annee, "D76", "D")
            pensions = _courant(s, "D62", annee, "S13")
            ecrire(s, "contribution_union", PUBLIC, "D76", contribution, "publie", "comptes")
            ecrire(s, "pensions", PUBLIC, "D62", pensions)
            publics -= contribution + pensions
        ecrire(s, "cooperation", PUBLIC, "D74", cooperation)
        ecrire(s, "transferts_publics", PUBLIC, "D7", publics - cooperation, "calcule", "bdp" if s == "C" else "bdp+comptes")
        ecrire(s, "capital", PRIVE, "D9", _courant(s, "KA", annee))

        # Placements: what residents of other countries put into France comes in, what residents of France put abroad goes out.
        cote = "L" if s == "C" else "A"
        dette = 0.0
        if s == "C":
            dette = sum(poste(f"S13.S1.T.L.FA.P.F3.{m}", annee) for m in "LS")
            ecrire(s, "dette_publique", PUBLIC, "F3", dette, "calcule")
        actions, titres = (poste(f"S1.S1.T.{cote}.FA.P.{i}._Z", annee) for i in ("F5", "F"))
        ecrire(s, "placements_directs", PRIVE, "F5", poste(f"S1.S1.T.{cote}.FA.D.F._Z", annee))
        ecrire(s, "placements_actions", PRIVE, "F5", actions)
        ecrire(s, "placements_obligations", PRIVE, "F3", titres - actions - dette, "calcule")
        ecrire(s, "placements_prets", PRIVE, "F4", poste(f"S1.S1.T.{cote}.FA.O.F._Z", annee))
    ecrire("D", "derives", PRIVE, "F7", poste("S1.S1.T.N.FA.F.F7.T", annee))
    ecrire("D", "reserves", PRIVE, "F2", poste("S121.S1.T.A.FA.R.F._Z", annee))
    ecrire("C", "inexplique", PRIVE, "ERREUR", poste(f"S1.S1.T.N.EO.{Z}", annee), "inconnu")
    return lignes


def _noeuds() -> dict[str, dict]:
    noeuds: dict[str, dict] = {
        PUBLIC: {"nom": "Administrations publiques", "colonne": 1, "ouvre": ["public", None], "note":
                 "État, collectivités et Sécurité sociale. Leurs achats à l'étranger ne sont pas publiés à part."},
        PRIVE: {"nom": "Entreprises, banques et ménages", "colonne": 1, "ouvre": ["economie", None], "note":
                "Tout ce que la source n'attribue pas aux administrations publiques, Banque de France comprise."},
    }  # fmt: skip

    def ajouter(code: str, nom: str, parent: str | None = None, note: str | None = None, deux: bool = True, autre: str = ""):
        """The same node on both sides, unless `deux` is false. `autre` names it when money goes out."""
        for cote, titre in (("e", nom), ("s", autre or nom)) if deux else ((code[0], nom),):
            cle = f"{cote}_{code}" if deux else code
            n = {"nom": titre, "colonne": 0 if cote == "e" else 2}
            noeuds[cle] = n | ({"parent": f"{cote}_{parent}"} if parent else {}) | ({"note": note} if note else {})

    ajouter("biens", "Biens vendus", autre="Biens achetés")
    ajouter("services", "Services vendus", autre="Services achetés")
    ajouter("revenus", "Salaires et revenus reçus", autre="Salaires et revenus versés")
    ajouter("transferts", "Transferts reçus", autre="Transferts versés")
    ajouter("placements", "Argent placé en France", autre="Argent placé à l'étranger", note=
            "Achats moins reventes dans l'année. Ce n'est pas un revenu : une dette ou une propriété y répond.")  # fmt: skip
    ajouter("e_inexplique", "Écart de mesure", deux=False, note="Ce que la source ne parvient pas à expliquer.")
    ajouter("s_retrait_inexplique", "Écart de mesure", deux=False, note="Ce que la source ne parvient pas à expliquer.")

    reparti = (
        "La balance des paiements ne donne que le total des biens. Il est réparti ici selon le commerce par produit de l'OCDE."
    )
    for code, (nom, _) in PRODUITS.items():
        ajouter(code, nom, "biens", reparti)
    ajouter("autres_biens", "Autres biens", "biens", reparti)
    ajouter("e_negoce", "Négoce international", deux=False, note="Biens achetés et revendus sans passer par la France, en net.")
    noeuds["e_negoce"]["parent"] = "e_biens"
    for code, (nom, _) in POSTES_SERVICES.items():
        ajouter(code, nom, "services")
    ajouter("travail", "Salaires des frontaliers", "revenus", "Gagnés dans un pays par des personnes qui vivent dans l'autre.")
    ajouter("revenus_directs", "Bénéfices des filiales à l'étranger", "revenus", autre="Bénéfices des filiales étrangères en France",
            note="Dividendes, intérêts entre sociétés d'un groupe, et bénéfices laissés dans la filiale.")  # fmt: skip
    ajouter("revenus_titres", "Dividendes et intérêts de titres", "revenus", "Hors intérêts des administrations publiques.")
    ajouter("revenus_autres", "Intérêts des prêts et dépôts", "revenus")
    ajouter("interets_publics", "Intérêts reçus par les administrations", "revenus", autre="Intérêts de la dette publique")
    noeuds["s_interets_publics"]["note"] = "La part des intérêts publics versée à des créanciers étrangers."
    ajouter(
        "union_production", "Aides de l'Union aux producteurs", "transferts", autre="Droits de douane et taxes versés à l'Union"
    )
    noeuds["e_union_production"]["note"] = "Surtout les aides agricoles, versées directement aux exploitations."
    ajouter("s_contribution_union", "Contribution au budget de l'Union", deux=False)
    ajouter("s_pensions", "Prestations versées à l'étranger", deux=False, note="Surtout des retraites.")
    for code in ("s_contribution_union", "s_pensions"):
        noeuds[code]["parent"] = "s_transferts"
    ajouter("cooperation", "Coopération internationale", "transferts")
    ajouter("transferts_publics", "Autres transferts publics", "transferts", "Impôts et cotisations payés de l'étranger compris.")
    noeuds["s_transferts_publics"].pop("note")
    ajouter("envois_familles", "Envois d'argent aux familles", "transferts")
    ajouter("transferts_prives", "Autres transferts privés", "transferts", "Primes et indemnités d'assurance, surtout.")
    ajouter("capital", "Aides à l'investissement et remises de dettes", "transferts")
    ajouter(
        "e_dette_publique", "Dette publique achetée par l'étranger", deux=False, note="Achats moins remboursements et reventes."
    )
    noeuds["e_dette_publique"]["parent"] = "e_placements"
    ajouter("placements_directs", CATEGORIES["D"], "placements")
    ajouter("placements_actions", "Actions et parts de fonds", "placements")
    ajouter("placements_obligations", "Obligations privées", "placements", autre="Obligations, publiques et privées")
    ajouter("placements_prets", CATEGORIES["O"], "placements")
    ajouter("s_derives", "Produits dérivés", deux=False, note="Contrats sur les taux, les changes ou les prix, en net.")
    ajouter("s_reserves", "Réserves de la Banque de France", deux=False, note="Or et devises.")
    for code in ("s_derives", "s_reserves"):
        noeuds[code]["parent"] = "s_placements"
    return noeuds


def _retraits(noeuds: dict[str, dict], flux: dict[int, list]) -> None:
    """Name the nodes that only exist when a placement is taken back."""
    for ligne in (x for lignes in flux.values() for x in lignes):
        for code in ligne[:2]:
            if code not in noeuds:
                cote, _, origine = code.split("_", 2)
                modele = noeuds[f"{'s' if cote == 'e' else 'e'}_{origine}"]
                famille = modele.get("parent", "")[2:] or origine
                noeuds[code] = {"nom": f"Retrait : {modele['nom'][0].lower()}{modele['nom'][1:]}", "colonne": 0 if cote == "e" else 2,
                                "parent": f"{cote}_{famille}", "note": "Les reventes ont dépassé les achats cette année-là."}  # fmt: skip


def _pays() -> dict[str, tuple[str, str]]:
    return {k: tuple(v) for k, v in DOSSIER.toml("pays.toml").items()}


def _change() -> dict[int, float]:
    return {x["annee"]: x["valeur"] for x in DOSSIER.lire("change")}


def partenaires() -> dict[int, list[list]]:
    """[country, goods sold, goods bought, services sold, services bought], in billions of euros, the rest of the world last."""
    noms, change = _pays(), _change()
    v: dict[int, dict[str, list[float | None]]] = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0, None, None]))
    for x in DOSSIER.lire_table("biens_partenaires"):
        achat = x["COUNTERPART_AREA"] == "FRA"
        pays, annee = x["REF_AREA"] if achat else x["COUNTERPART_AREA"], int(x["TIME_PERIOD"])
        v[annee][pays][int(achat)] = float(x["OBS_VALUE"]) / change[annee] / 1e3
    for x in DOSSIER.lire_table("services_partenaires"):
        if x["COUNTERPART_AREA"] in noms or x["COUNTERPART_AREA"] == MONDE:
            v[int(x["TIME_PERIOD"])][x["COUNTERPART_AREA"]][2 + (x["ACCOUNTING_ENTRY"] == "D")] = float(x["OBS_VALUE"]) / 1e3
    resultat = {}
    for annee, pays in sorted(v.items()):
        connus = {c: x for c, x in pays.items() if c in noms}
        lignes = [[noms[c][0], *x] for c, x in connus.items()]
        lignes.sort(key=lambda x: -sum(y or 0 for y in x[1:]))
        reste = [None if t is None else t - sum(x[i] or 0 for x in connus.values()) for i, t in enumerate(pays[MONDE])]
        resultat[annee] = [[n, *(None if y is None else round(y, 3) for y in x)] for n, *x in [*lignes, ["Autres pays", *reste]]]
    return resultat


def position() -> dict[int, dict]:
    """What France owns abroad and what it owes, at the end of each year, in billions of euros."""
    resultat: dict[int, dict] = defaultdict(lambda: {"avoirs": {}, "dettes": {}})
    for x in DOSSIER.lire("position"):
        _, _, _, _, _, _, _, _, cote, _, categorie, *_ = x["cle"].split(".")
        montant = round(x["valeur"] / 1e3, 1)
        if cote == "N":
            resultat[x["annee"]][{"_T": "net", "F": "derives"}[categorie]] = montant
        else:
            resultat[x["annee"]]["avoirs" if cote == "A" else "dettes"][categorie] = montant
    return dict(resultat)


def dette_publique() -> dict[int, dict]:
    """Who abroad holds France's public debt: the total from the national accounts, the countries from the IMF's survey."""
    noms = {iso2: nom for nom, iso2 in _pays().values()}
    euro = {int(x["TIME_PERIOD"]): float(x["OBS_VALUE"]) for x in DOSSIER_MONDE.lire_table("changes") if x["CURRENCY"] == "EUR"}
    par_pays: dict[int, list] = defaultdict(list)
    for x in DOSSIER.lire_table("creanciers"):
        annee = int(x["TIME_PERIOD"])
        if x["HOLDER"] in noms and (montant := float(x["OBS_VALUE"]) * euro[annee] / 1e9) >= 0.05:
            par_pays[annee].append([noms[x["HOLDER"]], round(montant, 2)])
    c = charger_pack("fr").charger()
    interets = {a: poste("S13.S1.T.D.D4P._T.F._Z", a) for a in ANNEES}
    return {
        a: {
            "etranger": round(c.detenteurs[a]["non_residents"] / 1e3, 1),
            "total": round(c.apu[a].dette / 1e3, 1),
            "interets_etranger": round(interets[a], 1),
            "interets": round(c.apu[a].interets / 1e3, 1),
            "pays": sorted(par_pays.get(a, []), key=lambda x: -x[1]),
        }
        for a in ANNEES
        if a in c.detenteurs and a in c.apu
    }


def titres_publics() -> list[list]:
    """[quarter, share held abroad in %, billions held abroad, billions in all], for the securities of the public debt."""
    v: dict[str, dict[str, float]] = defaultdict(dict)
    for x in DOSSIER.lire("titres_publics"):
        v[x["periode"]][x["cle"].split(".")[4]] = x["valeur"] / 1e3
    lus = sorted((t, x) for t, x in v.items() if len(x) == 2)
    return [[t, round(100 * x["W1"] / x["W0"], 2), round(x["W1"], 1), round(x["W0"], 1)] for t, x in lus]


def investissements() -> dict[int, dict]:
    """Who controls the companies held in France, and where France holds some, in billions of euros."""
    noms = _pays() | {"FRA": ("France, en passant par l'étranger", "FR")}
    resultat: dict[int, dict] = defaultdict(lambda: {"en_france": [], "a_l_etranger": [], "total": {}})
    vues = {("DI", "ULT"): "en_france", ("DO", "IMC"): "a_l_etranger"}
    for x in DOSSIER.lire_table("investissements"):
        vue = vues.get((x["MEASURE_PRINCIPLE"], x["LEVEL_COUNTERPART"]))
        if vue is None:
            continue
        ligne, montant = resultat[int(x["TIME_PERIOD"])], round(float(x["OBS_VALUE"]) / 1e3, 1)
        if x["COUNTERPART_AREA"] == MONDE:
            ligne["total"][vue] = montant
        elif x["COUNTERPART_AREA"] in noms and montant > 0:
            ligne[vue].append([noms[x["COUNTERPART_AREA"]][0], montant])
    for ligne in resultat.values():
        for vue in vues.values():
            ligne[vue].sort(key=lambda x: -x[1])
    return dict(sorted(resultat.items()))


def union() -> dict[int, dict]:
    """What France pays to the Union and what the Union spends in France, in billions of euros."""
    return {
        int(x["year"]): {
            "contribution": round(_public(int(x["year"]), "D76", "D"), 2),
            "douane": round(_courant("D", "D4O", int(x["year"])), 2),
            "depenses": round(float(x["expenditure"]) / 1e3, 2),
            "relance": round(float(x["ngeu_expenditure"] or 0) / 1e3, 2),
        }
        for x in DOSSIER_MONDE.lire_table("budget_union")
        if x["country_code"] == "FR" and int(x["year"]) in ANNEES
    }


def courant() -> dict[int, list[float]]:
    """What came in and what went out through trade, income and transfers, in billions of euros."""
    return {a: [round(_courant(s, "CA", a), 2) for s in "CD"] for a in ANNEES}


def soldes() -> dict[int, dict]:
    """What came in minus what went out, by kind, in billions of euros."""
    postes = {"biens": "G", "services": "S", "revenus": "IN1", "transferts": "IN2", "courant": "CA"}
    return {a: {k: round(_courant("C", i, a) - _courant("D", i, a), 2) for k, i in postes.items()} for a in ANNEES}


INVITE = (
    "Touchez un nom pour voir ce qu'il contient et son montant chaque année. Au milieu, les administrations publiques ouvrent sur "
    "leurs impôts et leurs dépenses, et le reste sur l'économie privée."
)
ABSENTS = (
    ("Qui achète et vend", "La source ne dit pas quelle part des biens et services est achetée par l'État, une entreprise ou un ménage."),
    ("Le détail des obligations", ("Le nom des créanciers de la dette publique n'est pas publié. On ne connaît que leur pays, et "
     "seulement pour ceux qui répondent à l'enquête du FMI ; les réserves des banques centrales n'y sont pas.")),
    ("Les vrais propriétaires", ("Un placement qui passe par le Luxembourg ou les Pays-Bas est compté dans ces pays, "
     "sauf pour les entreprises tenues en France, où l'investisseur final est connu.")),
    ("Les revenus par pays", "Dividendes, intérêts et salaires reçus et versés sont donnés pour le monde entier."),
)  # fmt: skip


def _sources() -> dict[str, dict]:
    def fiche(dossier, nom: str) -> dict:
        x = dossier.manifeste()[nom]
        # An extract made of several queries lists them all; the page links to the first.
        return {k: x[k] for k in ("titre", "producteur", "source", "extrait_le")} | {"url": x["url"].split()[0]}

    noms = {"bdp": "balance", "biens": "biens_produits", "biens_pays": "biens_partenaires", "services_pays": "services_partenaires",
            "position": "position", "investissements": "investissements", "creanciers": "creanciers", "titres": "titres_publics"}  # fmt: skip
    return {
        **{code: fiche(DOSSIER, nom) for code, nom in noms.items()},
        "comptes": fiche(flux_publics.dossier("fr"), "administrations"),
        "union": fiche(DOSSIER_MONDE, "budget_union"),
    }


def niveau_monde() -> dict:
    noeuds, flux = _noeuds(), {a: _flux(a) for a in ANNEES}
    _retraits(noeuds, flux)
    for code, n in noeuds.items():
        if n.get("parent", code)[2:] in ("placements", "inexplique", "retrait_inexplique"):
            n["lecture"] = TOUT
    return {
        "titre": "La France et le monde",
        "unite": "Md€",
        "annees": list(ANNEES),
        "lectures": {
            TOUT: {"nom": "Avec placements", "annees": list(ANNEES)},
            "courant": {"nom": "Sans placements", "annees": list(ANNEES)},
        },
        "suivi": False,
        "invite": INVITE,
        "noeuds": noeuds,
        "flux": flux,
        "sources": _sources(),
        "absents": [{"nom": n, "raison": r} for n, r in ABSENTS],
        "details": {
            "courant": courant(),
            "soldes": soldes(),
            "partenaires": partenaires(),
            "position": position(),
            "dette_publique": dette_publique(),
            "titres_publics": titres_publics(),
            "investissements": investissements(),
            "union": union(),
        },
    }
