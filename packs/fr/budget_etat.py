"""France's State budget and what it pays its operators, from the open data of the ministry of finance.

`python -m packs.fr.budget_etat extraire` downloads the extracts into `packs/fr/budget/extraits/`.
`python -m packs.fr.budget_etat` rebuilds from them the ledger files, the list of programmes and the operators: nothing in
those files is written by hand. What is a choice of ours is in `ministeres.toml` and `fonctions.toml`.
"""

import sys
import tomllib
import unicodedata
from collections import defaultdict
from pathlib import Path

from packs.commun import Dossier
from packs.format import Livre
from packs.fr.donnees_publiques import SITE, exporter, fiche, lire_csv, telecharger

DOSSIER = Dossier(Path(__file__).parent / "budget")
# For each extract: the dataset, then the columns kept, as published.
JEUX = {
    "plf_2025_depenses": (
        "plf25-depenses-2025-selon-destination",
        ("typebudget", "ministere", "libelle_ministere", "mission", "libelle_mission", "programme", "libelle_programme",
         "action", "sous_action", "categorie", "credit_de_paiement"),
    ),
    "plf_2025_recettes": (
        "plf25-recettes-du-budget-general", ("code_ligne_recettes", "type_de_recettes", "libelle", "montant_recettes_plf"),
    ),
    "credits_2024_2026": (
        "plf-2026-budget-vert",
        ("type_depense", "mission", "numero_programme", "programme", "code_depense", "libelle", "execution_2024_cp",
         "lfi_2025_cp_ou_prevision_2025_si_depense_fiscale", "plf_2026_cp_ou_prevision_2026_si_depense_fiscale"),
    ),
    "operateurs_subventions": (
        "plf-2027-pap-operateurs-subventions-lfi-n-1-et-plf-n",
        ("code_ministere", "ministere", "mission", "programme", "libelle_programme", "operateur", "lfi_n_1_cp_scsp_32",
         "lfi_n_1_cp_dot_fonds_propre_72", "lfi_n_1_cp_subv_inv_53", "lfi_n_1_cp_transferts_t6", "plf_n_cp_scsp_32",
         "plf_n_cp_dot_fonds_propre_72", "plf_n_cp_subv_inv_53", "plf_n_cp_transferts_t6"),
    ),
    "operateurs_liste": (
        "plf-2027-liste-d-operateurs-par-programme-et-ministere",
        ("siren", "statut", "libelle_operateur", "nom_categorie", "programme", "code_ministere", "ministere"),
    ),
    "operateurs_odac": ("liste-op-odac-27", ("nom_de_l_organisme", "odac_liste_insee_2024_arretee_en_mai_2026")),
}  # fmt: skip
ASSOCIATIONS = "projet-de-loi-de-finances-pour-2022-plf-2022-donnees-de-lannexe-jaune-effort-fin"
VIDES = {"", "-", "."}  # how that file writes an amount it does not give
BUDGETS = {"BG": "Budget général", "BA": "Budgets annexes", "CAS": "Comptes d'affectation spéciale", "CCF": "Prêts et avances"}
ETAT, NON_PUBLIE, MENAGES, ENTREPRISES, LOCAL, EUROPE = "etat", "S1N", "S1M", "S11", "S1313", "ue"
# The State's own categories of expense (article 5 of the budget act of 2001): name, operation, who is paid.
CATEGORIES = {
    "10": ("Dotations des pouvoirs publics", "D7", NON_PUBLIE),
    "21": ("Rémunérations", "D1", MENAGES),
    "22": ("Cotisations de l'employeur", "D1", NON_PUBLIE),
    "23": ("Prestations sociales et allocations diverses aux agents", "D1", MENAGES),
    "31": ("Fonctionnement", "P2", NON_PUBLIE),
    "32": ("Subventions pour charges de service public", "D73", NON_PUBLIE),
    "41": ("Intérêts de la dette négociable", "D41", NON_PUBLIE),
    "43": ("Charges financières diverses", "D41", NON_PUBLIE),
    "51": ("Investissement corporel", "P5", NON_PUBLIE),
    "52": ("Investissement incorporel", "P5", NON_PUBLIE),
    "53": ("Subventions pour charges d'investissement", "D9", NON_PUBLIE),
    "61": ("Transferts aux ménages", "D62", MENAGES),
    "62": ("Transferts aux entreprises", "D3", ENTREPRISES),
    "63": ("Transferts aux collectivités territoriales", "D73", LOCAL),
    "64": ("Transferts aux autres collectivités", "D75", NON_PUBLIE),
    "65": ("Appels en garantie", "D9", NON_PUBLIE),
    "71": ("Prêts et avances", "F4", NON_PUBLIE),
    "72": ("Dotations en fonds propres", "F5", NON_PUBLIE),
    "73": ("Participations financières", "F5", NON_PUBLIE),
}
# Revenue lines whose operation leaves no doubt, longest prefix first. Any other tax is a tax whose kind is not stated here.
RECETTES = {
    "1101": ("D51M", MENAGES), "1301": ("D51O", ENTREPRISES), "1302": ("D51O", ENTREPRISES), "1303": ("D51O", ENTREPRISES),
    "1406": ("D5", MENAGES), "1441": ("D51O", ENTREPRISES), "1501": ("D2", NON_PUBLIE), "1601": ("D211", NON_PUBLIE),
    "1705": ("D9", MENAGES), "1706": ("D9", MENAGES), "17": ("D2", NON_PUBLIE), "1": ("D5", NON_PUBLIE),
    "2301": ("P11", EUROPE), "2622": ("D74", EUROPE), "21": ("D4", NON_PUBLIE), "22": ("D4", NON_PUBLIE),
    "23": ("P11", NON_PUBLIE), "2411": ("F4", NON_PUBLIE), "2413": ("F4", NON_PUBLIE), "2499": ("F4", NON_PUBLIE),
    "24": ("D41", NON_PUBLIE), "2": ("D7", NON_PUBLIE),
    "31": ("D73", LOCAL), "32": ("D76", EUROPE),
}  # fmt: skip
AIDES = {
    "scsp_32": ("Subvention pour charges de service public", "D73"),
    "dot_fonds_propre_72": ("Dotation en fonds propres", "F5"),
    "subv_inv_53": ("Subvention d'investissement", "D9"),
    "transferts_t6": ("Transferts", "D73"),
}
HORS_PROGRAMMES = {
    "PSR-CT": (LOCAL, "D73", "Prélèvement pour les collectivités locales"),
    "PSR-UE": (EUROPE, "D76", "Prélèvement pour l'Union européenne"),
}
AUDIOVISUEL = "Avances à l'audiovisuel public"


def extraire() -> None:
    fiches = {}
    for nom, (jeu, champs) in JEUX.items():
        lignes = exporter(jeu)
        gardees = sorted(tuple(x[c] or "" for c in champs) for x in lignes)
        fiches[nom] = DOSSIER.figer_table(nom, champs, gardees, fiche(jeu))
    fiches["associations_2020"] = _extraire_associations()
    DOSSIER.ecrire_manifeste(fiches)


def _extraire_associations() -> dict:
    """The State's grants to associations are published one by one: only their total by programme is kept, no name."""
    url = f"{SITE}/api/explore/v2.1/catalog/datasets/{ASSOCIATIONS}/attachments/plf_2022_jaune_associations_csv"
    montants: dict[str, float] = defaultdict(float)
    for x in lire_csv(telecharger(url), "cp1252"):
        if x["Programme"].strip():
            nombre = "".join(x["Montant"].split()).replace("€", "").replace(",", ".")
            montants[x["Programme"].strip()] += 0.0 if nombre in VIDES else float(nombre)
    lignes = [(p, f"{m:.2f}") for p, m in sorted(montants.items())]
    return DOSSIER.figer_table("associations_2020", ("programme", "montant"), lignes, fiche(ASSOCIATIONS))


def _nombre(x: str) -> float:
    return float(x) if x else 0.0


def _code(nom: str) -> str:
    """A short readable code from a name: the acronym when the source puts one first."""
    tete = nom.replace("–", "-").replace("’", "'").split(" - ")[0]
    plat = unicodedata.normalize("NFD", tete).encode("ascii", "ignore").decode().lower()
    return "_".join("".join(c if c.isalnum() else " " for c in plat).split())


def plat(nom: str) -> str:
    return _code(nom.replace(" - ", " "))


def texte_toml(x: str) -> str:
    return '"' + x.replace("\\", "\\\\").replace('"', '\\"') + '"'


def ministere(code: str, programme: str = "") -> str:
    """The institution that answers to the State's code for a ministry, which outlives the ministry's changes of name."""
    x = tomllib.loads((DOSSIER.racine / "ministeres.toml").read_text(encoding="utf-8"))
    return x["programmes"].get(programme) or x["ministeres"][code]


def _depenses_2025() -> str:
    livre = Livre()
    for x in DOSSIER.lire_table("plf_2025_depenses"):
        nom, operation, vers = CATEGORIES[x["categorie"]]
        de, montant = ministere(x["ministere"], x["programme"]), _nombre(x["credit_de_paiement"])
        livre.ecrire(2025, de, vers, operation, montant, detail=nom, programme=x["programme"])
    for x in DOSSIER.lire_table("plf_2025_recettes"):
        ligne = x["code_ligne_recettes"].removesuffix(".0")
        operation, autre = next(RECETTES[ligne[:n]] for n in (4, 2, 1) if ligne[:n] in RECETTES)
        bouts = (ETAT, autre) if ligne[0] == "3" else (autre, ETAT)
        fonction = "GF0108" if ligne[0] == "3" else ""
        livre.ecrire(2025, *bouts, operation, _nombre(x["montant_recettes_plf"]), fonction, x["libelle"])
    return livre.texte()


def _credits(annee: int, colonne: str) -> str:
    livre = Livre()
    for x in DOSSIER.lire_table("credits_2024_2026"):
        if x["type_depense"] != "Crédits budgétaires":
            continue
        montant = _nombre(x[colonne])
        if x["code_depense"] in HORS_PROGRAMMES:
            vers, operation, detail = HORS_PROGRAMMES[x["code_depense"]]
            livre.ecrire(annee, ETAT, vers, operation, montant, "GF0108", detail)
        elif x["numero_programme"]:  # the other lines restate past years in the scope of 2026: they pay nobody
            livre.ecrire(annee, ETAT, NON_PUBLIE, "OTE", montant, programme=x["numero_programme"])
    return livre.texte()


def _codes_operateurs() -> dict[str, str]:
    noms = {x["nom_categorie"] for x in DOSSIER.lire_table("operateurs_liste")}
    codes = {nom: _code(nom) for nom in sorted(noms)}
    if len(set(codes.values())) < len(codes):
        raise ValueError("two operators share a code")
    return codes


def _aides_operateurs(annee: int, prefixe: str) -> str:
    livre, codes = Livre(), _codes_operateurs()
    for x in DOSSIER.lire_table("operateurs_subventions"):
        de = ministere(x["code_ministere"], x["programme"])
        for colonne, (nom, operation) in AIDES.items():
            montant = _nombre(x[f"{prefixe}_cp_{colonne}"])
            livre.ecrire(annee, de, codes[x["operateur"]], operation, montant, detail=nom, programme=x["programme"])
    return livre.texte()


def _programmes() -> str:
    """Budgets, then missions, then programmes. The names of 2025 come first, later lists only add what they lack."""
    postes: dict[str, tuple[str, str | None]] = {c: (n, None) for c, n in BUDGETS.items()}
    missions = {}
    for x in DOSSIER.lire_table("plf_2025_depenses"):
        postes.setdefault(x["mission"], (x["libelle_mission"], x["typebudget"]))
        postes.setdefault(x["programme"], (x["libelle_programme"], x["mission"]))
        missions[x["libelle_mission"]] = x["mission"]
    postes["AVA"] = (AUDIOVISUEL, "CCF")
    missions[AUDIOVISUEL] = "AVA"
    for nom in ("credits_2024_2026", "operateurs_subventions"):
        for x in DOSSIER.lire_table(nom):
            code = x.get("numero_programme", x["programme"])
            if x.get("type_depense", "Crédits budgétaires") == "Crédits budgétaires" and code and code not in postes:
                libelle = x["libelle_programme"] if nom == "operateurs_subventions" else x["programme"]
                postes[code] = (libelle, missions[x["mission"]])
    texte = "# Written by packs/fr/budget_etat.py from the extracts. Do not edit.\n"
    texte += 'nom = "Budgets, missions et programmes de l\'État"\nsource = "Projets de loi de finances pour 2025, 2026 et 2027"\n'
    for code, (nom, parent) in postes.items():
        texte += f"\n[postes.{code}]\nnom = {texte_toml(' '.join(nom.split()))}\n" + (f'parent = "{parent}"\n' if parent else "")
    return texte


def _operateurs() -> str:
    """One entry by operator, or by family of alike operators as the State's own list groups them."""
    source = "Annexe Opérateurs de l'État au projet de loi de finances pour 2027"
    odac = {plat(x["nom_de_l_organisme"]) for x in DOSSIER.lire_table("operateurs_odac") if x[JEUX["operateurs_odac"][1][1]]}
    familles = defaultdict(list)
    for x in DOSSIER.lire_table("operateurs_liste"):
        familles[x["nom_categorie"]].append(x)
    texte = "# Written by packs/fr/budget_etat.py from the extracts. Do not edit.\n"
    texte += (
        '\n[types_relation.chef_de_file]\nnom = "est le ministère chef de file de"\ninverse = "a pour ministère chef de file"\n'
    )
    acteurs, relations = "", ""
    for nom, code in _codes_operateurs().items():
        membres = familles[nom]
        if code != "france_travail":  # described with its history in institutions.toml
            acteurs += f"\n[acteurs.{code}]\nnom = {texte_toml(nom)}\n"
            acteurs += f'nature = "operateur"\nechelon = "national"\nsource = {texte_toml(source)}\n'
            if len(membres) > 1:
                acteurs += f"nombre = {len(membres)}\n"
            elif membres[0]["siren"]:
                acteurs += f'identifiants = {{ siren = "{membres[0]["siren"]}" }}\n'
        liens = {("chef_de_file", ministere(x["code_ministere"], x["programme"]), code) for x in membres}
        if all(plat(x["libelle_operateur"]) in odac for x in membres):
            liens.add(("fait_partie_de", code, ETAT))
        for type_, de, vers in sorted(liens):
            relations += f'\n[[relations]]\ntype = "{type_}"\nde = "{de}"\nvers = "{vers}"\nsource = {texte_toml(source)}\n'
    return texte + acteurs + relations


def _associations() -> str:
    livre, connus = Livre(), tomllib.loads(_programmes())["postes"]
    for x in DOSSIER.lire_table("associations_2020"):
        # Programmes closed since 2020 are in no later list: their number stays in the wording.
        ferme = x["programme"] not in connus
        detail = "Subventions aux associations" + (f", programme {x['programme']}, fermé depuis" if ferme else "")
        programme = "" if ferme else x["programme"]
        livre.ecrire(2020, ETAT, "S15", "D75", float(x["montant"]), detail=detail, programme=programme)
    return livre.texte()


def fichiers() -> dict[str, str]:
    """Every generated file, by name."""
    return {
        "projet_2025.csv": _depenses_2025(),
        "execution_2024.csv": _credits(2024, "execution_2024_cp"),
        "loi_2025.csv": _credits(2025, "lfi_2025_cp_ou_prevision_2025_si_depense_fiscale"),
        "projet_2026.csv": _credits(2026, "plf_2026_cp_ou_prevision_2026_si_depense_fiscale"),
        "operateurs_2026.csv": _aides_operateurs(2026, "lfi_n_1"),
        "operateurs_2027.csv": _aides_operateurs(2027, "plf_n"),
        "associations_2020.csv": _associations(),
        "programmes.toml": _programmes(),
        "operateurs.toml": _operateurs(),
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["extraire"]:
        extraire()
    for nom, texte in fichiers().items():
        (DOSSIER.racine / nom).write_text(texte, encoding="utf-8", newline="\n")
        print(nom, texte.count("\n"))
