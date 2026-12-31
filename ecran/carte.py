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
A level with `familles` holds many small ones, which `services.js` builds one at a time: see `packs/fr/un_service.py`. A node
opens one of them by [level, "family:code"], a family by [level, "family"], and the one named by `defaut` by [level, ""].
Its `mots` are the words the page puts around them.

`statut` is one of the codes of `packs/cartes/statuts.toml`. A `source` may name several, as in "a+b". `suivi` is false when a flow in and a flow out
have no common pot between them: the page then follows none to the other side. `invite` is what the page says before a node is
chosen, and `entetes` gives each year its title and the text under it. `verbes` replaces the
words said of a flow, for a level that shows what is held and owed. `details` belongs to the level's own panels, `panneaux` to
the tables under it: see `ecran/panneaux.py`.
"""

import json
from functools import partial
from pathlib import Path

from ecran.niveau_monde import niveau_monde
from ecran.panneaux import avec_panneaux
from modules.circuit.calage import lire_comportements
from modules.circuit.economie import lire_economie
from modules.circuit.modele import simuler
from modules.dette_publique.scenarios import base
from packs.cartes import par_statut, pour_la_page, statuts
from packs.fr.argent_public import affectees, niveau_public
from packs.fr.economie import niveau_economie
from packs.fr.entre_branches import niveau_branche
from packs.fr.finance import niveau_finance
from packs.fr.un_service import niveau_service

ICI = Path(__file__).parent
STATUTS = set(statuts())
CHAMPS_NOEUD = {
    "nom", "colonne", "parent", "source", "note", "ouvre", "affectation", "pour", "lecture", "nom_source",
}  # fmt: skip
# In the order of the zoom.
LUS = {
    "monde": niveau_monde, "economie": niveau_economie, "branche": niveau_branche, "finance": niveau_finance,
    "public": niveau_public, "service": niveau_service,
}  # fmt: skip


def _lire(code: str) -> dict:
    return avec_panneaux(code, LUS[code]())


NIVEAUX = {code: partial(_lire, code) for code in LUS}


def erreurs(niveaux: dict[str, dict]) -> list[str]:
    """What breaks the format, level by level. An empty list means that the page can be built."""
    trouvees = []
    for code, x in niveaux.items():

        def dire(texte, code=code):
            trouvees.append(f"{code} : {texte}")

        if "familles" in x:
            trouvees.extend(f"{code} : {t}" for t in _erreurs_familles(x, niveaux))
            continue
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
                if niveau not in niveaux or (noeud and not _existe(niveaux[niveau], noeud)):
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
        for c, p in x.get("panneaux", {}).items():
            if not set(p["source"].split("+")) <= set(sources):
                dire(f"tableau {c}, source inconnue {p['source']}")
            for ligne in (li for y in p.get("par_annee", {"": p}).values() for li in y["lignes"]):
                if len(ligne) != len(p["colonnes"]):
                    dire(f"tableau {c}, ligne de {len(ligne)} cases : {ligne[0]}")
                if inconnus := {v["n"] for v in ligne if isinstance(v, dict)} - set(noeuds):
                    dire(f"tableau {c}, nœud inconnu {', '.join(sorted(inconnus))}")
    return trouvees


def _existe(niveau: dict, noeud: str) -> bool:
    if "familles" not in niveau:
        return noeud in niveau["noeuds"]
    famille, _, code = noeud.partition(":")
    f = niveau["familles"].get(famille)
    return f is not None and (not code or code == "ensemble" or any(m[0] == code for m in f["membres"]))


def _erreurs_familles(x: dict, niveaux: dict[str, dict]) -> list[str]:
    trouvees = []
    connus = {f"{c}:{m[0]}" for c, f in x["familles"].items() for m in f["membres"]}
    if x["defaut"] not in connus:
        trouvees.append(f"membre par défaut inconnu {x['defaut']}")
    for c, f in x["familles"].items():
        for niveau, noeud in (li["ouvre"] for li in f["lignes"] if isinstance(li.get("ouvre"), list)):
            if niveau not in niveaux or (noeud and not _existe(niveaux[niveau], noeud)):
                trouvees.append(f"{c}, ouvre un nœud inconnu {niveau} {noeud}")
        if f["source"] not in x["sources"]:
            trouvees.append(f"{c}, source inconnue {f['source']}")
        trouvees += [f"{c}, côté {li['cote']}" for li in f["lignes"] if li["cote"] not in ("entre", "sort")]
        trouvees += [f"{c}, statut {li['statut']}" for li in f["lignes"] if li.get("statut", "publie") not in STATUTS]
        if len({m[0] for m in f["membres"]}) < len(f["membres"]):
            trouvees.append(f"{c}, deux membres ont le même code")
        for code, nom, _, _, lien, montants in f["membres"]:
            if "|" in nom or "\n" in nom or len(montants) > len(f["lignes"]) or (lien and lien not in connus):
                trouvees.append(f"{c}, membre refusé : {code} {nom}")
    return trouvees


def _serrer(niveau: dict) -> dict:
    """The members of each family as one text, a member a line: a page with 55 000 of them is half as heavy."""

    def ligne(m):
        return "|".join([*map(str, m[:3]), str(m[3] or ""), m[4], *(str(v or "") for v in m[5])])

    familles = {
        c: f | {"parts": par_statut(f), "membres": "\n".join(ligne(m) for m in f["membres"])}
        for c, f in niveau["familles"].items()
    }
    return niveau | {"familles": familles}


# What the simulator says of a change, by family of taxes or by tax. A tax that is in no line is one it does not cover.
MESURES = {
    "taxe_5111_L1": "tva", "fam_revenu": "impot_menages", "fam_societes": "impot_societes",
    "taxe_2100_L1": "impot_menages", "taxe_2200_L1": "cotisations_employeurs", "fam_salaires": "cotisations_employeurs",
}  # fmt: skip


def simulateur() -> dict:
    """The circuit's answer, over five years, to one point of GDP less of each kind of tax: the circuit is linear."""
    eco, c = lire_economie("fr"), lire_comportements()
    activite = {}
    for m in sorted(set(MESURES.values())):
        etats = simuler(eco, c, {m: (1.0,)}, 5)
        activite[m] = {x: [round(getattr(e, x), 5) for e in etats] for x in ("pib", "emploi", "solde_public")}
    return {"mesures": MESURES, "activite": activite, "pib": base("fr")[0].pib / 1e3}


def donnees() -> dict:
    niveaux = {code: lire() for code, lire in NIVEAUX.items()}
    if trouvees := erreurs(niveaux):
        raise ValueError("\n".join(trouvees[:20]))
    niveaux = {c: (_serrer(x) if "familles" in x else x) | {"fraicheur": pour_la_page(c)} for c, x in niveaux.items()}
    return {"niveaux": niveaux, "statuts": statuts(), "affectees": affectees(), "simulateur": simulateur()}


def construire() -> Path:
    # "<" is escaped so that no value can close the script element.
    json_sur = json.dumps(donnees(), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    page = (ICI / "gabarit_carte.html").read_text(encoding="utf-8")
    moteur = "\n".join(
        (ICI / nom).read_text(encoding="utf-8") for nom in ("carte.js", "services.js", "monde.js", "mesure.js", "panneaux.js")
    )
    page = page.replace("/*MOTEUR*/", moteur).replace("/*DONNEES*/null", json_sur)
    sortie = ICI.parent / "sorties" / "carte.html"
    sortie.parent.mkdir(exist_ok=True)
    sortie.write_text(page, encoding="utf-8", newline="\n")
    return sortie
