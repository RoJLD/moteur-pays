"""Build the map of France's money flows: one HTML file, one level per scale, all in the same format.

A level is a function that returns:

    titre, unite                     "L'argent public", "Md€"
    annees                           [2015, ...]
    lectures                         optional: {code: {nom, annees}}, several ways to read the right-hand side
    noeuds                           {code: {nom, colonne, parent, source, note, ouvre, affectation, pour, lecture}}
    flux                             {year: [[de, vers, operation, montant, statut, source], ...]}
    operations                       optional: names of the kinds of flow, for those between two nodes in the middle
    sources                          {code: {titre, producteur, url, extrait_le}}
    absents                          [{nom, raison}], what is not published, shown as it is

`colonne` is 0 on the left, 1 in the middle, 2 on the right. A node that is the `parent` of others is only their group: flows
go to the finest nodes. `ouvre` is [level, node or null]: what a click opens elsewhere. `affectation` is "affectee" when a tax is
reserved for the nodes named in `pour`, else "commune". Amounts are always positive; a correction runs the other way.
`statut` is "publie", "calcule" or "prorata". A `source` may name several, as in "a+b". `details` belongs to the level's own panels.
"""

import json
from pathlib import Path

from packs.fr.argent_public import affectees, niveau_public

ICI = Path(__file__).parent
STATUTS = {"publie", "calcule", "prorata"}
CHAMPS_NOEUD = {
    "nom", "colonne", "parent", "source", "note", "ouvre", "affectation", "pour", "lecture", "nom_source",
}  # fmt: skip
NIVEAUX = {"public": niveau_public}  # in the order of the zoom


def erreurs(niveaux: dict[str, dict]) -> list[str]:
    """What breaks the format, level by level. An empty list means that the page can be built."""
    trouvees = []
    for code, x in niveaux.items():

        def dire(texte, code=code):
            trouvees.append(f"{code} : {texte}")

        noeuds, sources, lectures = x["noeuds"], x["sources"], x.get("lectures", {})
        for c, n in noeuds.items():
            if inconnus := set(n) - CHAMPS_NOEUD:
                dire(f"{c}, champ inconnu {', '.join(sorted(inconnus))}")
            if n["colonne"] not in (0, 1, 2):
                dire(f"{c}, colonne {n['colonne']}")
            for lie in [n["parent"]] if n.get("parent") else []:
                if lie not in noeuds or noeuds[lie]["colonne"] != n["colonne"]:
                    dire(f"{c}, groupe {lie} inconnu ou dans une autre colonne")
            if n.get("source") and not set(n["source"].split("+")) <= set(sources):
                dire(f"{c}, source inconnue {n['source']}")
            if n.get("lecture") and n["lecture"] not in lectures:
                dire(f"{c}, lecture inconnue {n['lecture']}")
            if (n.get("affectation") == "affectee") != bool(n.get("pour")):
                dire(f"{c}, une taxe affectée dit ce qu'elle finance, une autre non")
            if n.get("ouvre"):
                niveau, noeud = n["ouvre"]
                if niveau not in niveaux or (noeud and noeud not in niveaux[niveau]["noeuds"]):
                    dire(f"{c}, ouvre un nœud inconnu")
        groupes = {n.get("parent") for n in noeuds.values()}
        for annee, lignes in x["flux"].items():
            if annee not in x["annees"]:
                dire(f"année {annee} absente de la liste")
            for de, vers, _, montant, statut, source in lignes:
                for c in (de, vers):
                    if c not in noeuds:
                        dire(f"{annee}, nœud inconnu {c}")
                    elif c in groupes:
                        dire(f"{annee}, {c} est un groupe : les flux vont à ses nœuds")
                if montant <= 0 or statut not in STATUTS or not set(source.split("+")) <= set(sources):
                    dire(f"{annee}, flux refusé de {de} vers {vers} : {montant}, {statut}, {source}")
    return trouvees


def donnees() -> dict:
    niveaux = {code: lire() for code, lire in NIVEAUX.items()}
    if trouvees := erreurs(niveaux):
        raise ValueError("\n".join(trouvees[:20]))
    return {"niveaux": niveaux, "affectees": affectees()}


def construire() -> Path:
    # "<" is escaped so that no value can close the script element.
    json_sur = json.dumps(donnees(), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    page = (ICI / "gabarit_carte.html").read_text(encoding="utf-8")
    page = page.replace("/*MOTEUR*/", (ICI / "carte.js").read_text(encoding="utf-8")).replace("/*DONNEES*/null", json_sur)
    sortie = ICI.parent / "sorties" / "carte.html"
    sortie.parent.mkdir(exist_ok=True)
    sortie.write_text(page, encoding="utf-8", newline="\n")
    return sortie
