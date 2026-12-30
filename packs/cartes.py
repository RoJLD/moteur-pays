"""What keeps the map of flows up to date: later editions of its sources, and what moved between two readings.

`python -m packs.cartes` asks each publisher whether a later edition is out, and writes the answer to `cartes/editions.json`.
`packs/rafraichir.py` runs it with the other tasks, compares the map before and after with `mesurer` and `comparer`, and keeps
the result in `cartes/journal.json`. The page shows both.
"""

import json
import re
import urllib.parse
from collections import defaultdict
from datetime import UTC, date, datetime
from pathlib import Path

from packs.commun import Dossier
from packs.fr.donnees_publiques import SITE
from packs.fr.donnees_publiques import telecharger as lire
from packs.ocde import telecharger as lire_ocde

RACINE = Path(__file__).parent
DOSSIER = Dossier(RACINE / "cartes")
DATA_GOUV = "https://www.data.gouv.fr/api/1/datasets"
OCDE = re.compile(r"sdmx\.oecd\.org/public/rest/data/([\w.]+),([\w@]+),([\d.]+)/")
SEUIL = 0.05  # billions of euros: a smaller move is counted, not named
MONTRES = 12  # moves named for each level
LECTURES = 6  # readings kept in the journal


def guets() -> list[dict]:
    return DOSSIER.toml("sources.toml")["guet"]


def sources() -> dict[str, dict[str, list[str]]]:
    return DOSSIER.toml("sources.toml")["sources"]


def statuts() -> dict[str, dict]:
    return DOSSIER.toml("statuts.toml")


def _fiche(dossier: str, extrait: str) -> dict:
    return Dossier(RACINE / dossier).manifeste()[extrait]


# Later editions


def _annee(texte: str) -> int:
    return int(texte) + (2000 if len(texte) == 2 else 0)


def _derniere(motif: str, noms: list[str]) -> int | None:
    trouvees = [_annee(m[1]) for n in noms if (m := re.fullmatch(motif, n))]
    return max(trouvees, default=None)


def _publiee(guet: dict, catalogue: list[str]) -> int | None:
    """The latest edition the publisher holds."""
    if "ressources" in guet:
        fichiers = json.loads(lire(f"{DATA_GOUV}/{guet['ressources']}/"))["resources"]
        return _derniere(guet["motif"], [x["url"] for x in fichiers])
    if "exercices" in guet:
        question = urllib.parse.urlencode({"select": "exer", "group_by": "exer", "order_by": "exer desc", "limit": 1})
        site = guet.get("site", SITE)
        reponse = lire(f"{site}/api/explore/v2.1/catalog/datasets/{guet['exercices']}/records?{question}")
        return int(json.loads(reponse)["results"][0]["exer"][:4])
    return _derniere(guet["motif"], catalogue)


def _tables_ocde() -> dict[tuple[str, str], dict[str, list[str]]]:
    """The tables of the OECD behind the map, with the version read and the sources that use it."""
    tables: dict[tuple, dict] = defaultdict(lambda: defaultdict(list))
    for niveau, siennes in sources().items():
        for code, (_, dossier, extrait) in siennes.items():
            for agence, table, version in OCDE.findall(_fiche(dossier, extrait).get("url", "")):
                if f"{niveau}.{code}" not in tables[agence, table][version]:
                    tables[agence, table][version].append(f"{niveau}.{code}")
    return tables


def chercher() -> dict[str, str]:
    """{"level.source": what is out that the map does not use yet}. A publisher that does not answer stops the task."""
    trouvees = {}
    catalogue = [x["dataset_id"] for x in json.loads(lire(f"{SITE}/api/explore/v2.1/catalog/exports/json?select=dataset_id"))]
    for g in guets():
        if "attendue" in g:
            continue
        publiee = _publiee(g, catalogue)
        if publiee is None or publiee < g["lue"]:
            raise RuntimeError(f"{g['nom']} : l'édition {g['lue']} n'est plus là où elle était")
        if publiee > g["lue"]:
            trouvees[f"{g['niveau']}.{g['source']}"] = f"{g['nom']} : l'édition {publiee} est parue, la carte lit {g['lue']}"
    for (agence, table), lues in _tables_ocde().items():
        url = f"https://sdmx.oecd.org/public/rest/dataflow/{agence}/{table}/latest?detail=allstubs"
        m = re.search(r'<structure:Dataflow\b[^>]*\bversion="([\d.]+)"', lire_ocde(url, "application/vnd.sdmx.structure+xml"))
        if not m:
            raise RuntimeError(f"{table} : l'OCDE ne dit plus sa dernière version")
        for version, codes in lues.items():
            if version != m[1]:
                trouvees |= dict.fromkeys(codes, f"OCDE, {table} : la version {m[1]} est parue, la carte lit la {version}")
    return trouvees


def _ecrire(nom: str, contenu: dict) -> None:
    texte = json.dumps(contenu, ensure_ascii=False, indent=2) + "\n"
    (DOSSIER.racine / nom).write_text(texte, encoding="utf-8", newline="\n")


def _lire(nom: str) -> dict:
    return json.loads((DOSSIER.racine / nom).read_text(encoding="utf-8"))


def a_relire(aujourdhui: date | None = None) -> dict[str, str]:
    """The editions found at the last refresh, and the sources copied by hand whose next edition should be out."""
    aujourdhui = aujourdhui or datetime.now(UTC).date()
    attendues = {
        f"{g['niveau']}.{g['source']}": f"{g['nom']} : l'édition suivante devrait être parue depuis le {g['attendue']:%d/%m/%Y}, "
        f"à relire à la main (la carte lit {g['lue']})"
        for g in guets()
        if "attendue" in g and g["attendue"] <= aujourdhui
    }
    return _lire("editions.json") | attendues


# What moved


def _montants(niveau: dict) -> dict[str, float]:
    """{"year|name": billions}: what each line of the map holds. For a service, "year|family : line", all members added up."""
    m: dict[str, float] = defaultdict(float)
    if "familles" in niveau:
        for f in niveau["familles"].values():
            for i, ligne in enumerate(f["lignes"]):
                if ligne.get("lecture") == "programme":
                    continue
                total = sum(x[5][i] for x in f["membres"] if i < len(x[5])) / 1e6
                m[f"{f['annee']}|{f['nom']} : {ligne['nom']} ({'recette' if ligne['cote'] == 'entre' else 'dépense'})"] += total
        return dict(m)
    noeuds = niveau["noeuds"]
    for annee, flux in niveau["flux"].items():
        for de, vers, _, montant, *_ in flux:
            for c in (de, vers):
                if noeuds[c]["colonne"] != 1:
                    parent = noeuds.get(noeuds[c].get("parent"), {}).get("nom")
                    m[f"{annee}|{parent + ', ' if parent else ''}{noeuds[c]['nom']}"] += montant
    return dict(m)


def parts(niveau: dict) -> dict[str, float]:
    """The share of each status in what comes in and what goes out, over the last year of the level. A service level adds up
    its families, each in its own year. Of several readings of the same money, only the first is counted."""
    m: dict[str, float] = defaultdict(float)
    if "familles" in niveau:
        for f in niveau["familles"].values():
            for statut, v in par_statut(f).items():
                m[statut] += v
    else:
        noeuds, annee = niveau["noeuds"], niveau["annees"][-1]
        lectures = [""] + [c for c, x in niveau.get("lectures", {}).items() if annee in x["annees"]][:1]
        for de, vers, _, montant, statut, _ in niveau["flux"][annee]:
            bouts = noeuds[de], noeuds[vers]
            if {x["colonne"] for x in bouts} != {1} and all(x.get("lecture", "") in lectures for x in bouts):
                m[statut] += montant
    total = sum(m.values())
    return {s: round(m[s] / total, 6) for s in statuts() if m[s]}


def par_statut(famille: dict) -> dict[str, float]:
    """What the members of a family receive and spend, by status, in thousands of euros."""
    premiere = next((x["lecture"] for x in famille["lignes"] if x.get("lecture")), "")
    m: dict[str, float] = defaultdict(float)
    for i, x in enumerate(famille["lignes"]):
        if x.get("lecture", premiere) == premiere:
            m[x.get("statut", "publie")] += sum(abs(y[5][i]) for y in famille["membres"] if i < len(y[5]))
    return {s: m[s] for s in statuts() if m[s]}


def mesurer() -> dict[str, dict]:
    """The map as the files make it now, level by level. A level that cannot be built says why and leaves the others alone."""
    from ecran.carte import NIVEAUX
    from packs.fr.argent_public import sans_nom

    sortie = {}
    for code, construire in NIVEAUX.items():
        try:
            niveau = construire()
            sortie[code] = {
                "titre": niveau["titre"],
                "a_nommer": sans_nom() if code == "public" else [],
                "montants": {k: round(v, 4) for k, v in _montants(niveau).items()},
                "parts": parts(niveau),
            }
        except Exception as e:  # noqa: BLE001 said in the report
            sortie[code] = {"titre": code, "erreur": f"{type(e).__name__}, {e}"}
    return sortie


def _periode(cle: str) -> str:
    """The year of an amount; for a service, its family too, since each family has a year of its own."""
    annee, nom = cle.split("|")
    return f"{nom.partition(' : ')[0]} {annee}" if " : " in nom else annee


def comparer(avant: dict[str, dict], apres: dict[str, dict]) -> dict[str, dict]:
    """For each level that moved: its new years, the largest moves in the years it already had, and how many others."""
    sortie = {}
    for code, y in apres.items():
        x = avant.get(code, {})
        if "erreur" in x or "erreur" in y or not x:
            continue
        a, b = x["montants"], y["montants"]
        connues, vues = ({_periode(k) for k in z} for z in (a, b))
        nouvelles = sorted(vues - connues)
        gardees = [k for k in a.keys() | b.keys() if _periode(k) in connues & vues]
        ecarts = [(k, a.get(k, 0.0), b.get(k, 0.0)) for k in gardees if abs(b.get(k, 0.0) - a.get(k, 0.0)) >= 1e-3]
        ecarts.sort(key=lambda e: (-abs(e[2] - e[1]), e[0]))
        nommes = [e for e in ecarts if abs(e[2] - e[1]) >= SEUIL][:MONTRES]
        if nouvelles or ecarts:
            sortie[code] = {
                "nouvelles": nouvelles,
                "revisions": [[k.split("|")[1], k.split("|")[0], v, w] for k, v, w in nommes],
                "autres": len(ecarts) - len(nommes),
            }
    return sortie


def noter(changements: dict[str, dict], mesures: dict[str, dict] | None = None) -> None:
    """Keep this reading in the journal, the latest first, and how sure the map is of its amounts, the latest last."""
    journal, jour = _lire("journal.json"), datetime.now(UTC).date().isoformat()
    nouveau = dict(journal)
    if changements:
        nouveau["lectures"] = [{"le": jour, "niveaux": changements}, *journal["lectures"]][:LECTURES]
    vues, sures = journal.get("mesures", []), {c: x["parts"] for c, x in (mesures or {}).items() if "parts" in x}
    if sures and (not vues or vues[-1]["niveaux"] != sures):  # one measure a day at most
        nouveau["mesures"] = [x for x in vues if x["le"] != jour] + [{"le": jour, "niveaux": sures}]
    if nouveau != journal:
        _ecrire("journal.json", nouveau)


def _milliards(x: float) -> str:
    return f"{x:,.2f}".replace(",", " ").replace(".", ",")


def _part(mesure: dict) -> str:
    return f"{100 * mesure['parts'].get('inconnu', 0.0):.2f} %".replace(".", ",") if "parts" in mesure else "?"


def rapport(avant: dict[str, dict], apres: dict[str, dict]) -> list[str]:
    """What the report of a refresh says of the map, in Markdown."""
    t = []
    erreurs = [f"- {code} : {x['erreur']}" for code, x in apres.items() if "erreur" in x]
    if erreurs:
        t += ["## La carte ne se construit plus avec ces données", "", *erreurs, ""]
    if changements := comparer(avant, apres):
        t += ["## Ce qui change sur la carte des flux", ""]
        for code, x in changements.items():
            t += [f"### {apres[code]['titre']}", ""]
            if x["nouvelles"]:
                t += [f"Années nouvelles : {', '.join(x['nouvelles'])}.", ""]
            if x["revisions"]:
                t += ["| Milliards d'euros | Année | Avant | Après |", "|---|---:|---:|---:|"]
                t += [f"| {nom} | {a} | {_milliards(v)} | {_milliards(w)} |" for nom, a, v, w in x["revisions"]] + [""]
            if x["autres"]:
                t += [f"{x['autres']} autres montants bougent moins.", ""]
    if parts_vues := [
        f"| {x['titre']} | {_part(avant.get(c, {}))} | {_part(x)} |"
        for c, x in apres.items()
        if "parts" in x and x["parts"] != avant.get(c, {}).get("parts")
    ]:
        t += ["## Part de l'argent dont on ignore l'origine ou l'usage", "", "| Niveau | Avant | Après |", "|---|---:|---:|"]
        t += [*parts_vues, ""]
    if neuves := [f"- {n}" for x in apres.values() for n in x.get("a_nommer", [])]:
        t += ["## Impôts nouveaux à nommer dans `packs/fr/argent_public/taxes.toml`", "", *neuves, ""]
    if editions := a_relire():
        t += ["## Éditions de la carte à relire", ""]
        t += [f"- {x}" for x in dict.fromkeys(editions.values())] + [""]
    return t


# For the page


def _derniere_periode(dossier: str, extrait: str) -> str:
    """The last period of an extract that holds one long series."""
    lignes = Dossier(RACINE / dossier).lire_table(extrait)
    champ = next((c for c in ("TIME_PERIOD", "annee") if c in lignes[0]), None)
    return max(x[champ] for x in lignes) if champ else ""


def pour_la_page(niveau: str) -> dict:
    """What a level says of its own freshness."""
    editions, journal = a_relire(), _lire("journal.json")
    jusqua = {code: _derniere_periode(d, e) for code, (_, d, e) in sources().get(niveau, {}).items()}
    return {
        "depuis": journal["depuis"],
        "lectures": [{"le": x["le"], **x["niveaux"][niveau]} for x in journal["lectures"] if niveau in x["niveaux"]],
        "mesures": [[x["le"], x["niveaux"][niveau]] for x in journal.get("mesures", []) if niveau in x["niveaux"]],
        "editions": {k.partition(".")[2]: v for k, v in editions.items() if k.startswith(f"{niveau}.")},
        "jusqua": {k: v for k, v in jusqua.items() if v},
    }


if __name__ == "__main__":
    noter({}, mesurer())
    _ecrire("editions.json", trouvees := chercher())
    print("\n".join(trouvees.values()) or "Aucune édition plus récente.")
