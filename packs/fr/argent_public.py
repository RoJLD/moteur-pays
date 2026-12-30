"""France's public money, tax by tax: who receives each tax, and what each level of government spends on.

`python -m packs.fr.argent_public` downloads the extracts into `packs/fr/argent_public/extraits/`.
`niveau_public()` turns them into one level of the map of flows, in the format that `ecran/carte.py` checks.

Three publications are joined, all in the national accounts' terms:

- the OECD's Revenue Statistics name every French tax and the level of government that receives it;
- the OECD's table of spending by function says what each level spends on, and what it hands to another level for it;
- the ledger of `packs/flux_publics.py` holds everything else, and the totals both must meet.

What a tax pays for is only followed when the law reserves it for one purpose: `taxes.toml` lists those, with our reading of
the function they feed. Everything else goes into a common pot, and the screen can only share it out in proportion.
"""

import csv
import io
from collections import defaultdict
from functools import cache
from pathlib import Path

from packs.commun import Dossier
from packs.flux_publics import ECART, charger, dossier, totaux_publies
from packs.fr.donnees_publiques import exporter, fiche
from packs.ocde import API, LICENCES, PackOCDE, table, telecharger
from socle.nomenclature import commune

DOSSIER = Dossier(Path(__file__).parent / "argent_public")
DEBUT = "2015"  # first year of the ledger
CAISSES = {"S1311": "État et ses opérateurs", "S1313": "Collectivités locales", "S1314": "Sécurité sociale"}
UNION = "S1315"
# The family of services that a level of government opens in the last level of the map.
SERVICES = {"S1311": ["service", "ministeres"], "S1313": ["service", "communes"], "S1314": ["service", "securite_sociale"]}
JEU_TAXES = "OECD.CTP.TPS,DSD_REV_OECD@DF_REVFRA,2.2"
JEU_AFFECTEES = "plf2024-v-and-m-t1-liste-des-taxes-affectees"
TABLES = {
    "fonctions": (
        "Dépenses de chaque niveau d'administration par fonction, et ce qu'il verse aux autres pour chacune, annuel",
        "OECD.SDD.NAD,DSD_NASEC10@DF_TABLE11,1.1",
        f"A.{{pays}}.S13+{'+'.join(CAISSES)}._Z+{'+'.join(CAISSES)}.D.OTE+D4+D7+D9...XDC....",
    )
}
# The columns of the list of earmarked taxes, whose header takes two lines at the source.
AFFECTEES = {
    "nature_juridique_du_beneficiaire": "secteur", "empty": "categorie", "empty1": "siren", "empty3": "beneficiaire",
    "empty4": "taxe", "empty5": "rendement_2022", "empty8": "rendement_2023", "empty11": "rendement_2024",
    "reference_juridique": "reference",
}  # fmt: skip


# Extracts


def _extraire_recettes() -> dict:
    url = f"{API}/{JEU_TAXES}/all?startPeriod={DEBUT}&dimensionAtObservation=AllDimensions&format=csvfilewithlabels"
    texte = telecharger(url, "application/vnd.sdmx.data+csv; charset=utf-8; labels=both", langue="fr")
    lignes = set()
    for brute in list(csv.reader(io.StringIO(texte)))[1:]:
        x = dict(zip(ENTETE, brute, strict=True))
        if x["OBS_VALUE"] and float(x["OBS_VALUE"]):  # most of the list's 180 taxes were abolished: their zeros are left out
            nom = x["nom_total"] if x["CTRY_SPECIFIC_REVENUE"] == "_T" else x["nom"]
            lignes.add((x["REVENUE_CODE"], x["STANDARD_REVENUE"], nom, x["SECTOR"], x["TIME_PERIOD"], x["OBS_VALUE"]))
    champs = ("code", "categorie", "nom", "secteur", "annee", "montant")
    return DOSSIER.figer_table(
        "recettes", champs, sorted(lignes),
        {
            "titre": "Recettes fiscales de la France, impôt par impôt et par administration qui les reçoit, M€, annuel",
            "source": "OCDE, Statistiques des recettes publiques, jeu DF_REVFRA", "producteur": "OCDE",
            "licence": LICENCES["OCDE"], "url": url,
        },
    )  # fmt: skip


# The answer puts each code beside its label, and the labels' own headers change with the language: columns go by position.
ENTETE = (
    "STRUCTURE", "STRUCTURE_ID", "STRUCTURE_NAME", "ACTION", "REF_AREA", "pays", "MEASURE", "mesure", "SECTOR", "nom_secteur",
    "STANDARD_REVENUE", "nom_total", "CTRY_SPECIFIC_REVENUE", "nom", "UNIT_MEASURE", "unite", "FREQ", "frequence",
    "TIME_PERIOD", "periode", "OBS_VALUE", "valeur", "OBS_STATUS", "statut", "UNIT_MULT", "puissance", "REVENUE_CODE",
    "nom_code", "DECIMALS", "decimales",
)  # fmt: skip


def _extraire_affectees() -> dict:
    lignes = [tuple((x[c] or "").strip() for c in AFFECTEES) for x in exporter(JEU_AFFECTEES)]
    gardees = sorted(x for x in lignes if x[0] != "Secteur")  # the second line of the header
    return DOSSIER.figer_table("affectees", AFFECTEES.values(), gardees, fiche(JEU_AFFECTEES))


def _extraire_fonctions() -> dict:
    observations, x = table("fonctions", "FRA", DEBUT, TABLES)
    return DOSSIER.figer("fonctions", [y for y in observations if y[2] and float(y[2])], x)


def extraire() -> None:
    fiches = {
        "recettes": _extraire_recettes(),
        "fonctions": _extraire_fonctions(),
        "affectees": _extraire_affectees(),
    }
    DOSSIER.ecrire_manifeste(fiches)
    for nom, x in fiches.items():
        print(f"{nom}: {x['observations']} observations")


# The level of the map

# What is on the left, in this order: a family's name, then the OECD's categories it gathers. A family of one tax is that tax.
FAMILLES = {
    "fam_revenu": ("Impôts sur le revenu et CSG", ("1110",)),
    "fam_societes": ("Impôts sur les bénéfices", ("1210",)),
    "fam_cotisations": ("Cotisations sociales", ("2100", "2200", "2300")),
    "fam_salaires": ("Taxes sur les salaires", ("3000",)),
    "fam_tva": ("TVA", ("5111",)),
    "fam_consommation": ("Énergie, tabac, alcool et autres produits", ("5121", "5123", "5128")),
    "fam_services": ("Assurances, jeux, véhicules et autres services", ("5126", "5212", "5213", "5220")),
    "fam_patrimoine": ("Impôts sur le patrimoine", ("4110", "4120", "4210", "4220", "4310", "4320", "4400")),
    "fam_production": ("Autres impôts des entreprises", ("5113", "6100", "6200")),
}
AUTRES = {  # what is not a tax: name, then the ledger's operations
    "rec_ventes": ("Ventes de biens et services", ("P11", "P131", "P1O")),
    "rec_propre": ("Production gardée pour soi", ("P12",)),
    "rec_propriete": ("Dividendes, intérêts et loyers reçus", ("D4", "D41")),
    "rec_union": ("Versé par l'Union européenne et l'étranger", ("D74", "D76")),
    "rec_transferts": ("Amendes, dons et autres transferts reçus", ("D39", "D7", "D71", "D75")),
}
IMPOTS = ("D2", "D211", "D29", "D5", "D51M", "D51O")
NATURES = {  # what is on the right when read by kind of payment: name, group, the ledger's operations
    "nat_prestations": ("Prestations versées aux ménages", None, ("D62",)),
    "nat_soins": ("Soins et services remboursés", None, ("D632",)),
    "nat_salaires": ("Salaires et pensions des agents", None, ("D1",)),
    "nat_achats": ("Achats", None, ("P2",)),
    "nat_investissement": ("Investissements", None, ("P5", "NP")),
    "nat_interets": ("Intérêts de la dette", None, ("D4", "D41")),
    "nat_subventions": ("Subventions aux entreprises", None, ("D3",)),
    "nat_union": ("Contribution à l'Union européenne", "nat_autres", ("D76",)),
    "nat_cooperation": ("Coopération internationale", "nat_autres", ("D74",)),
    "nat_associations": ("Associations et transferts divers", "nat_autres", ("D7", "D71", "D75")),
    "nat_aides_investissement": ("Aides à l'investissement", "nat_autres", ("D9",)),
    "nat_impots": ("Impôts payés par les administrations", "nat_autres", ("D29", "D5")),
}
MISSIONS = {  # plainer names than the official ones, which the screen also gives
    "GF01": "Services généraux, dette et recherche",
    "GF04": "Économie, emploi, énergie et transports",
    "GF06": "Logement et aménagement",
    "GF08": "Sport, culture et médias",
    "GF10": "Retraites, famille, chômage et solidarité",
}
NOTES = {
    "rec_propre": "Logiciels, recherche ou travaux qu'une administration produit pour elle-même. Une écriture comptable : aucun "
    "argent n'entre.",
    "rec_imputees": "Ce que l'État compte comme cotisation pour les pensions de ses agents. Une écriture comptable, sans caisse "
    "de retraite derrière.",
    "rec_credits": "Des crédits d'impôt dépassent l'impôt dû et sont payés. Les comptes les inscrivent en recette ici, et en "
    "dépense à droite.",
    "emprunt": "Ce que les recettes ne couvrent pas. Calculé : dépenses moins recettes.",
    "excedent": "Ce que les recettes dépassent. Calculé : recettes moins dépenses.",
    "dep_non_recouvre": "Impôts et cotisations comptés à gauche parce qu'ils sont dus, mais qui ne seront jamais payés.",
    "dep_revision": "Les dépenses par mission sont publiées plus tôt que les derniers comptes. L'écart n'est pas encore réparti.",
    "dep_union": "Perçu en France pour le compte de l'Union, hors du budget des administrations françaises.",
    "S1311": "L'État, et des centaines d'organismes nationaux, comme les universités ou France Travail. La source ne les sépare pas.",
    "S1313": "Communes, intercommunalités, départements, régions, et leurs organismes.",
    "S1314": "Régimes de base et complémentaires, assurance chômage, hôpitaux.",
    UNION: "Impôts perçus en France pour l'Union européenne.",
}
SANS_NOM = "Impôt apparu à la dernière lecture : son nom est celui de la source, et son usage n'est pas encore vérifié."
ABSENTS = {
    "Qui, de l'État ou de ses opérateurs, reçoit chaque impôt": "Les comptes nationaux les réunissent. La liste des taxes "
    "affectées nomme les opérateurs, mais en prévision et pas dans les mêmes termes.",
    "Le chemin d'un euro du pot commun": "Aucune loi ne le fixe : la carte ne peut que répartir au prorata.",
    "Les missions de la dernière année": "Les dépenses par mission sortent environ un an après les autres comptes.",
    "Les impôts regroupés par la source": "Quelques lignes s'appellent « autres », sans dire ce qu'elles contiennent.",
    "Ce que paient les ménages et les entreprises": "La source classe les impôts par objet. Pour la TVA ou l'énergie, elle ne "
    "dit pas qui les supporte.",
}


@cache
def recettes() -> dict[tuple[int, str, str], float]:
    """(year, sector, code without its prefix) -> M EUR."""
    return {
        (int(x["annee"]), x["secteur"], x["code"].removeprefix("FRA_")): float(x["montant"])
        for x in DOSSIER.lire_table("recettes")
    }


@cache
def taxes() -> dict[str, dict]:
    """Each tax with our name for it and the source's own, and the category it belongs to. A tax that `taxes.toml` does not know
    yet keeps the source's name, so that a new tax never stops the map; `sans_nom` lists them."""
    decrites, fiches = DOSSIER.toml("taxes.toml"), {}
    for x in DOSSIER.lire_table("recettes"):
        code = x["code"].removeprefix("FRA_")
        if "_L" in code and code[0].isdigit():
            decrites.setdefault(code, {"nom": x["nom"], "note": SANS_NOM})
        if code in decrites:
            fiches[code] = {**decrites[code], "categorie": x["categorie"].removeprefix("T_"), "nom_source": x["nom"]}
    return fiches


def sans_nom() -> list[str]:
    return [f"{code}, {t['nom_source']}" for code, t in taxes().items() if t.get("note") == SANS_NOM]


@cache
def par_taxe() -> dict[tuple[int, str, str], float]:
    """(year, sector, tax). A category whose named taxes do not add up to its total keeps the rest under its own code."""
    v, t = recettes(), taxes()
    nommes: dict[tuple, float] = defaultdict(float)
    sortie = {}
    for (annee, secteur, code), montant in v.items():
        if "_L" in code and code[0].isdigit():
            sortie[annee, secteur, code] = montant
            nommes[annee, secteur, t[code]["categorie"]] += montant
    for code in (c for c in t if "_L" not in c):
        for annee, secteur in {k[:2] for k in v}:
            reste = v.get((annee, secteur, code), 0.0) - nommes[annee, secteur, code]
            if abs(reste) > 2:  # rounding in the source
                sortie[annee, secteur, code] = reste
    return {k: x for k, x in sortie.items() if k[1] in (*CAISSES, UNION)}


@cache
def par_fonction() -> dict[tuple[int, str, str], tuple[float, float]]:
    """(year, level, function) -> what goes out of government, and what is handed to the other levels."""
    total, verse = {}, defaultdict(float)
    for x in PackOCDE(DOSSIER.racine, "FRA", {}).lire("fonctions"):
        cle = x["annee"], x["SECTOR"], x.get("EXPENDITURE", "_T")
        if x["TRANSACTION"] == "OTE":
            total[cle] = x["valeur"]
        elif x["SECTOR"] in CAISSES and x.get("COUNTERPART_SECTOR") in CAISSES:
            verse[cle] += x["valeur"]
    return {k: (x - verse[k], verse[k]) for k, x in total.items()}


def _noeuds() -> dict[str, dict]:
    noeuds = {}
    fonctions = commune("fonctions").postes
    for famille, (nom, categories) in FAMILLES.items():
        siennes = [c for c in taxes() if taxes()[c]["categorie"] in categories]
        if len(siennes) > 1:
            noeuds[famille] = {"nom": nom, "colonne": 0}
        for c in siennes:
            t = taxes()[c]
            noeuds[f"taxe_{c}"] = {
                "nom": t["nom"], "colonne": 0, "parent": famille if len(siennes) > 1 else None, "source": "taxes",
                "nom_source": t["nom_source"], "note": t.get("note"), "affectation": "affectee" if "pour" in t else "commune",
                "pour": [f"dep_{f}" for f in t.get("pour", [])],
            }  # fmt: skip
    noeuds["fam_autres"] = {"nom": "Recettes qui ne sont pas des impôts", "colonne": 0}
    noms = {k: nom for k, (nom, _) in AUTRES.items()}
    noms |= {"rec_imputees": "Cotisations comptées pour les pensions des agents", "rec_credits": "Crédits d'impôt remboursés"}
    noms["rec_capital"] = "Autres transferts en capital reçus"
    for c, nom in noms.items():
        noeuds[c] = {"nom": nom, "colonne": 0, "parent": "fam_autres", "source": "taxes" if c == "rec_credits" else "comptes"}
    noeuds["emprunt"] = {"nom": "Emprunt (déficit)", "colonne": 0, "source": "comptes"}
    for c, nom in (CAISSES | {UNION: "Union européenne"}).items():
        noeuds[c] = {"nom": nom, "colonne": 1, "source": "comptes", "ouvre": SERVICES.get(c)}
    for c, p in fonctions.items():
        noeuds[f"dep_{c}"] = {
            "nom": MISSIONS.get(c, p.nom), "nom_source": p.nom, "colonne": 2, "parent": f"dep_{p.parent}" if p.parent else None,
            "source": "fonctions", "lecture": "mission",
        }  # fmt: skip
    noeuds["dep_revision"] = {"nom": "Révisions pas encore réparties", "colonne": 2, "source": "comptes", "lecture": "mission"}
    noeuds["nat_autres"] = {"nom": "Autres dépenses", "colonne": 2, "lecture": "nature"}
    for c, (nom, parent, _) in NATURES.items():
        noeuds[c] = {"nom": nom, "colonne": 2, "parent": parent, "source": "comptes", "lecture": "nature"}
    noeuds["dep_non_recouvre"] = {"nom": "Impôts jamais encaissés", "colonne": 2, "source": "taxes"}
    noeuds["excedent"] = {"nom": "Excédent mis de côté", "colonne": 2, "source": "comptes"}
    noeuds["dep_union"] = {"nom": "Reversé à l'Union européenne", "colonne": 2, "source": "taxes"}
    for c, note in NOTES.items():
        noeuds[c]["note"] = note
    return noeuds


def _flux(annee: int) -> list[list]:
    """Every flow of one year, in M EUR: [from, to, kind, amount, status, source]. A correction may be negative here."""
    v, ledger, lignes = recettes(), defaultdict(float), []
    internes = {*CAISSES, "S13"}
    entre: dict[tuple, float] = defaultdict(float)
    for x in charger("fr").ecritures:
        if x.annee != annee:
            continue
        if x.detail == ECART:  # tax revenue the State hands over: it counts as less revenue for one, more for the other
            if x.vers != "S1311" and x.vers in CAISSES:
                entre["S1311", x.vers, "D733"] += x.montant
        elif x.de in internes and x.vers in internes:
            entre[x.de, x.vers, x.operation] += x.montant
        elif x.vers in CAISSES:
            ledger[x.vers, "C", x.operation] += x.montant
        elif x.de in CAISSES:
            ledger[x.de, "D", x.operation] += x.montant

    def ajouter(de, vers, operation, montant, statut="publie", source="comptes"):
        lignes.append([de, vers, operation, montant, statut, source])

    for (a, secteur, code), montant in par_taxe().items():
        if a == annee:
            statut = "inconnu" if taxes()[code].get("inconnu") else "calcule" if "_L" not in code else "publie"
            ajouter(f"taxe_{code}", secteur, "impot", montant, statut, "taxes")
            if secteur == UNION:
                ajouter(UNION, "dep_union", "impot", montant, "publie", "taxes")
    for (de, vers, operation), montant in entre.items():
        ajouter(de, vers, operation, montant, "calcule" if operation == "D733" else "publie")

    for s in CAISSES:

        def lu(sens, operations, s=s):
            return sum(ledger[s, sens, o] for o in operations)

        perdus = -v.get((annee, s, "AF"), 0.0)
        reclasses = -v.get((annee, s, "AD"), 0.0)  # taxes for the OECD, sales for the national accounts
        successions = v.get((annee, s, "4300"), 0.0)
        recus = {c: lu("C", operations) for c, (_, operations) in AUTRES.items()}
        recus["rec_ventes"] -= reclasses
        for c, montant in recus.items():
            ajouter(c, s, "recette", montant, "calcule" if c == "rec_ventes" and reclasses else "publie")
        ajouter("rec_imputees", s, "recette", lu("C", ("D61",)))
        ajouter("rec_credits", s, "recette", v.get((annee, s, "AE"), 0.0), "publie", "taxes")
        ajouter("rec_capital", s, "recette", lu("C", ("D9",)) - successions + perdus, "calcule")
        ajouter(s, "dep_non_recouvre", "depense", perdus, "publie", "taxes")
        for c, (_, _, operations) in NATURES.items():
            ajouter(s, c, "depense", lu("D", operations))
        depenses = sum(x for (qui, sens, _), x in ledger.items() if qui == s and sens == "D")
        missions = {f: x for (a, qui, f), (x, _) in par_fonction().items() if (a, qui) == (annee, s) and f != "_T"}
        if missions:
            for f, montant in missions.items():
                if len(f) == 6:
                    ajouter(s, f"dep_{f}", "depense", montant, "calcule", "fonctions")
            ajouter(s, "dep_revision", "depense", depenses - sum(x for f, x in missions.items() if len(f) == 6), "inconnu")
        total = totaux_publies("fr")
        manque = total[annee, s, "D"] - total[annee, s, "C"]
        ajouter("emprunt", s, "emprunt", max(manque, 0.0), "calcule")
        ajouter(s, "excedent", "excedent", max(-manque, 0.0), "calcule")
    return lignes


def _positif(lignes: list[list]) -> list[list]:
    """In billions. A negative correction is written as a flow the other way, so that every amount is positive."""
    sortie = []
    for de, vers, operation, montant, statut, source in lignes:
        if abs(montant) >= 0.5:
            bouts = (de, vers) if montant > 0 else (vers, de)
            sortie.append([*bouts, operation, round(abs(montant) / 1e3, 4), statut, source])
    return sortie


def niveau_public() -> dict:
    annees = charger("fr").annees
    flux = {a: _positif(_flux(a)) for a in annees}
    vus = {c for lignes in flux.values() for x in lignes for c in x[:2]}
    noeuds = _noeuds()
    gardes = vus | {noeuds[c].get("parent") for c in vus}
    fiches, comptes = DOSSIER.manifeste(), dossier("fr").manifeste()["administrations"]
    return {
        "titre": "L'argent public",
        "unite": "Md€",
        "annees": annees,
        "lectures": {
            "mission": {"nom": "Par mission", "annees": sorted({k[0] for k in par_fonction()})},
            "nature": {"nom": "Par type de dépense", "annees": annees},
        },
        "noeuds": {c: {k: y for k, y in x.items() if y not in (None, [])} for c, x in noeuds.items() if c in gardes},
        "flux": flux,
        "operations": {c: p.nom for c, p in commune("operations").postes.items()} | {"D733": "Recettes fiscales transférées"},
        "sources": {
            c: {"titre": x["titre"], "producteur": x["producteur"], "url": x["url"], "extrait_le": x["extrait_le"]}
            for c, x in (("taxes", fiches["recettes"]), ("fonctions", fiches["fonctions"]), ("comptes", comptes))
        },
        "absents": [{"nom": nom, "raison": raison} for nom, raison in ABSENTS.items()],
    }


def affectees() -> list[list]:
    """The earmarked taxes of the 2024 budget bill, by receiver: sector, receiver, tax, then M EUR for 2022, 2023 and 2024."""
    lignes = []
    for x in DOSSIER.lire_table("affectees"):
        montants = [round(float(x[f"rendement_{a}"]) / 1e6, 3) if x[f"rendement_{a}"] else None for a in (2022, 2023, 2024)]
        if any(montants):
            lignes.append([x["secteur"], x["beneficiaire"], x["taxe"], *montants])
    return sorted(lignes, key=lambda x: -(x[-1] or 0))


if __name__ == "__main__":
    extraire()
