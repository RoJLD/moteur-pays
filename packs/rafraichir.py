"""Refresh every extract from its source, bring the projections up to date, and say what changed.

`python -m packs.rafraichir`            everything; about two hours, because the OECD allows 60 downloads an hour
`python -m packs.rafraichir fr us`      only some of `TACHES`

Files change in place, for `git diff` to show; nothing is committed here. The report, in French, goes to
`sorties/rafraichissement.md`. A source that fails leaves its extracts as they were and is named in the report, and the
exit code is then 1. `.github/workflows/donnees.yml` runs this twice a month, and every working day for `PUBLICATIONS`, and
opens a pull request. When an expectation of `attentes/` meets its figure, the report starts with the comparison.
"""

import contextlib
import csv
import io
import json
import runpy
import subprocess
import sys
import traceback
from collections import Counter
from pathlib import Path

from packs import cartes, ocde
from packs.calibrage import PAYS as PAYS_RECALES

RACINE = Path(__file__).parents[1]
PACKS = RACINE / "packs"
RAPPORT = RACINE / "sorties" / "rafraichissement.md"
PAUSE = 61.0  # seconds between two downloads from the OECD
TACHES = {
    "fr": ("packs.fr.extraire",),
    "dette_insee": ("packs.fr.insee",),
    "prix_fr": ("packs.fr.prix",),
    "budget_mensuel": ("packs.fr.budget_mensuel",),
    "editions_cartes": ("packs.cartes",),
    "exterieur": ("packs.fr.exterieur",),
    "economie": ("packs.fr.economie",),
    "finance": ("packs.fr.finance",),
    "a_part": ("packs.fr.a_part",),
    "entre_branches": ("packs.fr.entre_branches",),
    "de": ("packs.de.extraire",),
    "it": ("packs.it.extraire",),
    "us": ("packs.us.extraire",),
    "jp": ("packs.jp.extraire",),
    "kr": ("packs.kr.extraire",),
    "br": ("packs.br.extraire",),
    "budget": ("packs.fr.budget_etat", "extraire"),
    "argent_public": ("packs.fr.argent_public",),
    "un_service": ("packs.fr.un_service",),
    "local": ("packs.fr.local", "extraire"),
    "etages": ("packs.fr.etages", "regions", "departements", "communes", "groupements"),
    "dotations": ("packs.fr.dotations_communes",),
    "dotations_criteres": ("packs.fr.dgf_criteres",),
    "un_a_un": ("packs.fr.un_a_un",),
    "etages_us": ("packs.us.etages", "etats"),
    "etages_fiches": (
        "packs.etages_par_fiche",
        *(
            f"us/etages/{k}"
            for k in ("collectivites", "comtes", "villes", "communes", "districts_scolaires", "districts_speciaux")
        ),
    ),
    "services": ("packs.fr.services",),
    "annuaire": ("packs.fr.annuaire", "extraire"),
    "flux": ("packs.flux_publics",),
    "flux_fmi": ("packs.flux_fmi",),
    "structure": ("packs.structure",),
    "menages": ("packs.menages",),
    "branches": ("packs.ocde_branches",),
    "monde": ("packs.monde.extraire",),
    "aide_commerce": ("packs.aide_commerce.extraire",),
    "regalien": ("modules.regalien.extraire",),
    "performance": ("packs.fr.performance",),
    "administration": ("packs.fr.etat",),
}
ETATS = {"ok": "passe", "echec": "échoue", "absent": "pas encore jugé", None: "n'existe pas"}


# Extracts


def _photo() -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in PACKS.rglob("*") if p.suffix in (".csv", ".json", ".toml")}


def _restaurer(avant: dict[Path, bytes]) -> None:
    for p in _photo().keys() - avant.keys():
        p.unlink()
    for p, octets in avant.items():
        if not p.exists() or p.read_bytes() != octets:
            p.write_bytes(octets)


def _cellule(x: str) -> str:
    """A number without the noise a sum in floating point leaves in its last digits."""
    try:
        return f"{float(x):.13g}"
    except ValueError:
        return x


def _lignes(octets: bytes) -> list[tuple[str, ...]]:
    return [tuple(map(_cellule, x)) for x in csv.reader(io.StringIO(octets.decode("utf-8"), newline=""))]


def garder_inchanges(avant: dict[Path, bytes]) -> None:
    """Put back the extracts whose figures did not move, with their date: a refresh only shows what it changed."""
    for chemin in PACKS.rglob("extraits/manifeste.json"):
        if chemin not in avant or chemin.read_bytes() == avant[chemin]:
            continue
        anciennes, fiches = json.loads(avant[chemin]), json.loads(chemin.read_bytes())
        for nom in fiches.keys() & anciennes.keys():
            p = chemin.with_name(f"{nom}.csv")
            if p in avant and _lignes(p.read_bytes()) == _lignes(avant[p]):
                p.write_bytes(avant[p])
                fiches[nom] = anciennes[nom]
        if fiches == anciennes:
            chemin.write_bytes(avant[chemin])
        else:
            chemin.write_text(json.dumps(fiches, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def _nombre(x: float) -> str:
    return f"{x:,.10g}".replace(",", " ").replace(".", ",").replace("-", "−")


def comparer(avant: bytes, apres: bytes) -> str:
    """What moved in one extract: observations added, withdrawn, revised, and the largest revision."""
    a, b = _lignes(avant), _lignes(apres)
    if a[0] != b[0] or a[0] != ("KEY", "TIME_PERIOD", "OBS_VALUE"):
        x, y = Counter(a), Counter(b)
        return f"{(y - x).total()} lignes nouvelles ou modifiées, {(x - y).total()} lignes retirées ou remplacées"
    x, y = ({(k, p): v for k, p, v in t[1:]} for t in (a, b))
    revisees = [c for c in x.keys() & y.keys() if x[c] != y[c]]
    parts = [f"{len(y.keys() - x.keys())} ajoutées", f"{len(x.keys() - y.keys())} retirées", f"{len(revisees)} révisées"]
    texte = ", ".join(p for p in parts if not p.startswith("0 "))
    if ajoutees := y.keys() - x.keys():
        texte += f". Dernière période ajoutée : {max(p for _, p in ajoutees)}"
    chiffrees = [(abs(float(y[c]) / float(x[c]) - 1), c) for c in revisees if x[c] and y[c] and float(x[c])]
    if chiffrees:
        part, c = max(chiffrees)
        texte += f". Plus forte révision : {_nombre(round(100 * part, 1))} %, `{c[0]}` en {c[1]}, "
        texte += f"de {_nombre(float(x[c]))} à {_nombre(float(y[c]))}"
    return texte


def differences(avant: dict[Path, bytes]) -> list[str]:
    lignes = []
    for p, octets in sorted(_photo().items()):
        if avant.get(p) == octets or p.name == "manifeste.json":
            continue
        nom = p.relative_to(PACKS).as_posix()
        if p not in avant:
            lignes.append(f"- `{nom}` : nouveau")
        elif p.suffix == ".csv":
            lignes.append(f"- `{nom}` : {comparer(avant[p], octets)}")
        else:
            lignes.append(f"- `{nom}` : recalculé")
    return lignes


# Results


def mesurer() -> dict:
    """The headline results and the checks of every country, with the files as they are now."""
    from modules.dette_publique.controles import controler
    from modules.dette_publique.dynamique import Reglages, projeter
    from modules.dette_publique.scenarios import base, charger_pack
    from modules.plans.hypotheses import ecoles
    from modules.plans.lecture import dette
    from modules.plans.plan import plans

    resultats, controles, avertissements = {}, {}, []
    for code in ("fr", *PAYS_RECALES):
        pack = charger_pack(code)
        depart, t = base(code)
        observes = pack.charger(pack.PERIMETRES[0]).ratios
        reference = {a.annee: a.ratio for a in projeter(depart, t)}
        resultats[f"{pack.NOM}, dernière dette publiée ({max(observes)})"] = 100 * observes[max(observes)]
        for a in (2030, 2035):
            resultats[f"{pack.NOM}, dette {a}"] = 100 * reference[a]
        choc = projeter(depart, t, Reglages(debut=2027, taux=0.01))
        resultats[f"{pack.NOM}, dette 2035 si les taux montent d'un point"] = 100 * choc[-1].ratio
        for c in controler(code):
            for x in c.lignes:
                controles[f"{pack.NOM} : {x.objet}"] = [x.etat, x.attendu, x.obtenu]
        recente = max(pack.charger(pack.PERIMETRES[0]).apu)
        if recente > depart.annee:
            avertissements.append(
                f"{pack.NOM} : la source publie les comptes de {recente}, la projection part encore de {depart.annee}"
            )
    for p in plans().values():
        for code, ratio in dette(p).par_ecole.items():
            resultats[f"France, plan « {p.nom} », école {ecoles()[code].nom}, dette 2035"] = ratio
    return {"resultats": resultats, "controles": controles, "avertissements": avertissements}


def _tout_mesurer() -> dict:
    """The expectations first and on their own: an engine that stops must not hide a publication we were waiting for."""
    from modules.attentes import messages

    sortie = {}
    for nom, calcul in (
        ("attentes", lambda: {"attentes": messages()}),
        ("moteur", mesurer),
        ("cartes", lambda: {"cartes": cartes.mesurer()}),
    ):
        try:
            sortie |= calcul()
        except Exception as e:  # noqa: BLE001 said in the report
            traceback.print_exc()
            sortie["erreur"] = f"{nom} : {type(e).__name__}, {e}"
    return sortie


def _mesurer_a_part() -> dict:
    """In a process of its own: the packs keep in memory what they have read."""
    r = subprocess.run(
        [sys.executable, "-m", "packs.rafraichir", "--mesurer"], cwd=RACINE, capture_output=True, text=True, check=False
    )
    if r.returncode:
        return {"erreur": r.stderr.strip().splitlines()[-1]}
    return json.loads(r.stdout)


def _recaler_a_part() -> str | None:
    r = subprocess.run([sys.executable, "-m", "packs.calibrage"], cwd=RACINE, capture_output=True, text=True, check=False)
    return r.stderr.strip().splitlines()[-1] if r.returncode else None


def _pourcent(x: float | None) -> str:
    return "absent" if x is None else f"{x:.1f}".replace(".", ",")


def rapport(donnees: list[str], avant: dict, apres: dict, echecs: dict[str, str]) -> str:
    """The report, in Markdown: what a reader must decide on first."""
    t = ["# Rafraîchissement des données", ""]
    if echecs:
        t += ["## Ce qui n'a pas pu être rafraîchi", "", "Les données d'avant sont gardées.", ""]
        t += [f"- {nom} : {raison}" for nom, raison in echecs.items()] + [""]
    carte = cartes.rapport(avant.get("cartes", {}), apres.get("cartes", {}))
    if not donnees:
        return "\n".join([*t, "Aucun chiffre n'a changé dans les sources interrogées.", "", *carte])
    # A publication we had an expectation for comes first: it is what the reader waits for.
    t += [m for nom, m in apres.get("attentes", {}).items() if m != avant.get("attentes", {}).get(nom)]
    if "erreur" in apres:
        t += ["## Le moteur ne tourne plus avec ces données", "", f"`{apres['erreur']}`", ""]
    else:
        if "erreur" in avant:
            t += [f"Le moteur ne tournait pas avec les données d'avant (`{avant['erreur']}`) : tout apparaît comme nouveau.", ""]
            avant = {"resultats": {}, "controles": {}}
        t += ["## Résultats qui changent", ""]
        x, y = avant["resultats"], apres["resultats"]
        change = [n for n in {**x, **y} if _pourcent(x.get(n)) != _pourcent(y.get(n))]
        if change:
            t += ["En % du PIB.", "", "| | Avant | Après |", "|---|---:|---:|"]
            t += [f"| {n} | {_pourcent(x.get(n))} | {_pourcent(y.get(n))} |" for n in change] + [""]
        else:
            t += ["Aucun, au dixième de point de PIB près.", ""]
        t += ["## Contrôles de fiabilité", ""]
        x, y = avant["controles"], apres["controles"]
        absent = [None, "", ""]
        bascule = [n for n in {**x, **y} if x.get(n, absent)[0] != y.get(n, absent)[0]]
        for n in bascule:
            a, b = x.get(n, absent), y.get(n, absent)
            detail = f" (attendu {b[1]}, obtenu {b[2]})" if b[0] else ""
            t.append(f"- {n} : {ETATS[a[0]]} avant, {ETATS[b[0]]} maintenant{detail}")
        rates = sum(v[0] == "echec" for v in y.values())
        t += ["" if bascule else "Aucun contrôle ne change d'état.", f"{rates} échecs sur {len(y)} lignes contrôlées.", ""]
        t += ["Les tolérances n'ont pas bougé.", ""]
        if apres["avertissements"]:
            t += ["## À reprendre à la main", ""] + [f"- {x}" for x in apres["avertissements"]] + [""]
    t += carte
    t += ["## Données qui changent", "", *donnees, ""]
    if any("`fr/extraits/" in d for d in donnees):
        t += ["Les hypothèses de projection de la France viennent du Sénat et du Gouvernement : elles se relisent à la main.", ""]
    return "\n".join(t)


def _lancer(tache: tuple[str, ...]) -> None:
    """Run a pack's own command in this process, where the pause between two downloads is kept."""
    module, *arguments = tache
    anciens = sys.argv
    sys.argv = [module, *arguments]
    try:
        runpy.run_module(module, run_name="__main__")
    finally:
        sys.argv = anciens


def main(noms: list[str]) -> int:
    if inconnues := set(noms) - set(TACHES):
        print(f"Inconnu : {', '.join(sorted(inconnues))}. Au choix : {', '.join(TACHES)}")
        return 2
    depart, resultats, echecs = _photo(), _mesurer_a_part(), {}
    ocde.PAUSE_OCDE = PAUSE if not noms else 0.0
    for nom in noms or TACHES:
        print(f"== {nom}", flush=True)
        avant = _photo()
        try:
            _lancer(TACHES[nom])
            garder_inchanges(avant)
        except (Exception, SystemExit) as e:  # noqa: BLE001 one source down must not stop the others
            traceback.print_exc()
            _restaurer(avant)
            echecs[nom] = f"{type(e).__name__}, {e}"
    avant = _photo()
    if erreur := _recaler_a_part():
        _restaurer(avant)
        echecs["hypothèses de projection"] = erreur
    donnees = differences(depart)
    apres = _mesurer_a_part() if donnees else resultats
    texte = rapport(donnees, resultats, apres, echecs)
    cartes.noter(cartes.comparer(resultats.get("cartes", {}), apres.get("cartes", {})), apres.get("cartes"))
    RAPPORT.parent.mkdir(exist_ok=True)
    RAPPORT.write_text(texte, encoding="utf-8", newline="\n")
    print(texte)
    return 1 if echecs else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--mesurer"]:
        with contextlib.redirect_stdout(sys.stderr):
            mesures = _tout_mesurer()
        print(json.dumps(mesures, ensure_ascii=False))
    else:
        sys.exit(main(sys.argv[1:]))
