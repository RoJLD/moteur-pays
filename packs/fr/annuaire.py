"""The State's own organisation chart, from the public directory (api-lannuaire.service-public.fr).

`python -m packs.fr.annuaire extraire` downloads it; `python -m packs.fr.annuaire` rebuilds `annuaire/administrations.toml`.
Kept: independent authorities, institutions, and what sits directly under each ministry. Ministers' offices are left out,
and so is whatever `institutions.toml` or the operators' list already describes.
"""

import json
import sys
import tomllib
from collections import Counter
from pathlib import Path

from packs.commun import Dossier
from packs.fr.budget_etat import plat, texte_toml
from packs.fr.donnees_publiques import exporter, fiche

ICI = Path(__file__).parent
DOSSIER = Dossier(ICI / "annuaire")
SITE, JEU = "https://api-lannuaire.service-public.fr", "api-lannuaire-administration"
CHAMPS = ("id", "parent", "rang", "nom", "type_organisme", "siren", "url_service_public")
INDEPENDANTES, GOUVERNEMENT, INSTITUTIONS = (
    "Autorités indépendantes", "Gouvernement (Premier ministre et ministères)", "Institutions et juridictions",
)  # fmt: skip
PERSONNES = ("Cabinet", "Ministre ", "Secrétaire d'État")  # offices that change with each government
# The directory's kinds: ours, and whether the body is part of its ministry or only attached to it.
NATURES = {
    "Administration centrale (ou Ministère)": ("administration", "fait_partie_de"),
    "Service à compétence nationale": ("administration", "fait_partie_de"),
    "Service déconcentré": ("administration", "fait_partie_de"),
    "Autorité administrative indépendante": ("autorite", "rattache"),
    "Autorité publique indépendante": ("autorite", "rattache"),
    "Conseil, comité, commission (organisme consultatif)": ("conseil", "rattache"),
    "Établissement public": ("operateur", "rattache"),
    "Établissement d'enseignement": ("operateur", "rattache"),
    "Groupement d'intérêt public": ("operateur", "rattache"),
    "Juridiction": ("juridiction", "rattache"),
    "Institution": ("organe", "rattache"),
}
VOCABULAIRE = """
[natures.administration]
nom = "Direction ou service de l'État"

[natures.autorite]
nom = "Autorité indépendante"

[natures.conseil]
nom = "Conseil ou commission"

[types_relation.rattache]
nom = "est rattaché à"
inverse = "a pour organisme rattaché"
"""


def extraire() -> None:
    lignes = {x["id"]: x for x in exporter(JEU, SITE, select="id,nom,type_organisme,siren,hierarchie,url_service_public",
                                          where='categorie="SI"')}  # fmt: skip

    def fils(code: str) -> list[str]:
        liens = json.loads(lignes[code]["hierarchie"] or "[]")
        return [x["service"] for x in liens if x["type_hierarchie"] == "Service Fils" and x["service"] in lignes]

    racine = next(c for c, x in lignes.items() if x["nom"] == "Administration centrale")
    gardees, reste = [], [(racine, "", 0)]
    while reste:
        code, parent, rang = reste.pop()
        x = lignes[code] | {"parent": parent, "rang": str(rang)}
        gardees.append(tuple(" ".join((x[c] or "").split()) for c in CHAMPS))
        if rang < 3:
            reste += [(f, code, rang + 1) for f in fils(code)]
    DOSSIER.ecrire_manifeste({"etat": DOSSIER.figer_table("etat", CHAMPS, sorted(gardees), fiche(JEU, SITE))})


def _connus() -> tuple[dict[str, str], set[str]]:
    """What the other files describe, by plain name, and the registration numbers already used."""
    noms, sirens = {}, set()
    for chemin in ("institutions.toml", "budget/operateurs.toml"):
        for code, a in tomllib.loads((ICI / chemin).read_text(encoding="utf-8"))["acteurs"].items():
            for nom in {a["nom"], a["nom"].split(" - ")[0], a["nom"].split(" - ")[-1]}:
                noms[plat(nom)] = code
            sirens |= set(a.get("identifiants", {}).values())
    return noms, sirens


def administrations() -> str:
    lignes = {x["id"]: x for x in DOSSIER.lire_table("etat")}
    noms, sirens = _connus()
    codes: dict[str, str] = {}  # directory id -> our code, for the ministries and institutions already described
    for x in lignes.values():
        if x["rang"] == "2" and (code := noms.get(plat(x["nom"]))):
            codes[x["id"]] = code
    ministeres = [x for x in lignes.values() if x["rang"] == "2" and lignes[x["parent"]]["nom"] == GOUVERNEMENT]
    if absents := [x["nom"] for x in ministeres if x["id"] not in codes]:
        raise ValueError(f"ministries missing from institutions.toml: {absents}")

    nouveaux = [x for x in lignes.values() if x["rang"] == "2" and x["id"] not in codes]
    nouveaux += [x for x in lignes.values() if x["rang"] == "3" and lignes[x["parent"]] in ministeres]
    nouveaux = [
        x for x in nouveaux
        if x["type_organisme"] in NATURES and not x["nom"].startswith(PERSONNES) and x["siren"] not in sirens and plat(x["nom"].split(" (")[0]) not in noms
    ]  # fmt: skip
    homonymes = Counter(plat(x["nom"]) for x in nouveaux)
    acteurs, relations = {}, []
    for x in sorted(nouveaux, key=lambda x: (x["nom"], x["parent"])):
        nature, lien = NATURES[x["type_organisme"]]
        dessus = codes.get(x["parent"], "etat")
        code, nom = plat(x["nom"].split(" (")[0]), x["nom"]
        if homonymes[plat(x["nom"])] > 1:
            code, nom = f"{code}_{dessus}", f"{nom} ({lignes[x['parent']]['nom']})"
        if code in acteurs or code in noms.values():
            code = f"{code}_{x['id'][:4]}"
        siren = f'identifiants = {{ siren = "{x["siren"]}" }}\n' if x["siren"] else ""
        source = texte_toml(x["url_service_public"] or fiche(JEU, SITE)["source"])
        acteurs[code] = f'nom = {texte_toml(nom)}\nnature = "{nature}"\nechelon = "national"\nsource = {source}\n{siren}'
        relations.append((lien if dessus != "etat" or nature == "operateur" else "fait_partie_de", code, dessus, source))
    texte = "# Written by packs/fr/annuaire.py from the public directory. Do not edit.\n" + VOCABULAIRE
    texte += "".join(f"\n[acteurs.{c}]\n{a}" for c, a in acteurs.items())
    for type_, de, vers, source in relations:
        texte += f'\n[[relations]]\ntype = "{type_}"\nde = "{de}"\nvers = "{vers}"\nsource = {source}\n'
    return texte


if __name__ == "__main__":
    if sys.argv[1:] == ["extraire"]:
        extraire()
    (DOSSIER.racine / "administrations.toml").write_text(administrations(), encoding="utf-8", newline="\n")
