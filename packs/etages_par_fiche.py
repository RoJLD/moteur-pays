"""Members of a level read from a public file that the level's own `etage.toml` describes: no code for the source.

python -m packs.etages_par_fiche us/etages/comtes us/etages/villes      # freeze what each file names

The file is a long table, one amount a line: who, which group of lines, which item, how much. It may be of fixed width
or CSV, alone or inside a zip. `[lecture]` says where each field is, which group to keep and what unit amounts are in;
`[formules]` says which items add up to receipts, spending and capital outlay; `[transferts]` names the items that come
from above. Accounts kept by a chart of accounts are added up by `membres_par_plan`, from the chart's rules that the
level's file names. A source that is neither still needs a reader of its own.
"""

import csv
import io
import sys
import urllib.request
import zipfile
from collections.abc import Iterable
from fnmatch import fnmatchcase
from functools import cache
from pathlib import Path

from modules.etages.etage import Membre
from packs.commun import Dossier

RACINE = Path(__file__).parent
CHEMIN_ENTIER = True  # this reader is given a level's whole path under `packs/`, not its last folder
CHAMPS = ("membre", "groupe", "code", "montant")


def dossier(etage: str) -> Dossier:
    return Dossier(RACINE / etage)


@cache
def fiche_etage(etage: str) -> dict:
    return dossier(etage).toml("etage.toml")


def _texte(lecture: dict) -> str:
    demande = urllib.request.Request(lecture["url"], headers={"User-Agent": "python-urllib"})
    with urllib.request.urlopen(demande, timeout=300) as reponse:
        octets = reponse.read()
    if "dans_zip" in lecture:
        with zipfile.ZipFile(io.BytesIO(octets)) as z:
            octets = z.read(lecture["dans_zip"])
    return octets.decode(lecture.get("encodage", "utf-8"))


def _lignes(lecture: dict) -> list[dict[str, str]]:
    """Every line of the source as the four fields, by the positions or the column names the file gives."""
    colonnes, texte = lecture["colonnes"], _texte(lecture)
    if lecture["format"] == "largeur_fixe":  # positions count from 1 and include both ends, as documentation writes them
        return [{k: x[a - 1 : b].strip() for k, (a, b) in colonnes.items()} for x in texte.splitlines()]
    if lecture["format"] == "csv":
        return [{k: x[nom].strip() for k, nom in colonnes.items()} for x in csv.DictReader(io.StringIO(texte))]
    raise ValueError(f"unknown format {lecture['format']}: `largeur_fixe` or `csv`")


def _parmi(code: str, motifs: list[str]) -> bool:
    return any(fnmatchcase(code, m) for m in motifs)


def _compte(e: dict, code: str, motifs: list[str]) -> bool:
    """Whether an item counts in a sum: it fits one of the sum's patterns and none of those left out of every sum."""
    return _parmi(code, motifs) and not _parmi(code, e["formules"].get("hors", []))


def extraire(etage: str) -> None:
    """Freeze every amount a formula or a transfer reads for the group kept, and what the level above says it pays."""
    e = fiche_etage(etage)
    lecture, miroir = e["lecture"], e.get("miroir_codes", {})
    motifs = [m for k, ms in e["formules"].items() if k != "hors" for m in ms]
    transferts = {c for codes in e["transferts"].values() for c in codes}
    lignes = sorted(
        tuple(x[c] for c in CHAMPS)
        for x in _lignes(lecture)
        if (x["groupe"] == lecture["groupe"] and (_compte(e, x["code"], motifs) or x["code"] in transferts))
        or (x["groupe"] == miroir.get("groupe") and _parmi(x["code"], miroir["codes"]))
    )
    notice = {"titre": f"{e['nom']} : montants par code, {e['annee']}", "url": lecture["url"]}
    notice |= {k: lecture[k] for k in ("source", "producteur", "licence")}
    d = dossier(etage)
    d.ecrire_manifeste({"codes": d.figer_table("codes", CHAMPS, lignes, notice)})


def _par_membre(etage: str, groupe: str) -> dict[str, dict[str, float]]:
    """Amounts by item for each member's code, for one group of lines, in the currency's own unit."""
    unite, sortie = fiche_etage(etage)["lecture"]["unite"], {}
    for x in dossier(etage).lire_table("codes"):
        if x["groupe"] == groupe:
            sortie.setdefault(x["membre"], {})[x["code"]] = unite * float(x["montant"])
    return sortie


def _sommes(e: dict, codes: dict[str, float]) -> dict[str, float]:
    """Receipts, spending, capital outlay and each kind of transfer, added up as the level's file says."""
    sommes = {nom: sum(v for k, v in codes.items() if _compte(e, k, ms)) for nom, ms in e["formules"].items() if nom != "hors"}
    return sommes | {sorte: sum(codes.get(k, 0.0) for k in ks) for sorte, ks in e["transferts"].items()}


def _noms(e: dict) -> dict[str, str]:
    """Members' names by code, from a table another level has frozen: the file names the level, the table and its columns."""
    n = e["lecture"]["noms"]
    return {x[n["cle"]]: x[n["nom"]] for x in dossier(n["etage"]).lire_table(n["table"])}


def membres(etage: str) -> list[Membre]:
    """One member for each code that has receipts. Current spending is spending less capital outlay."""
    e = fiche_etage(etage)
    noms, sortie = _noms(e), []
    for cle, codes in sorted(_par_membre(etage, e["lecture"]["groupe"]).items()):
        s = _sommes(e, codes)
        if cle != e["lecture"].get("ensemble") and s["recettes"]:
            sortie.append(Membre(noms[cle], s["recettes"], s["depenses"] - s["capital"], 0.0, {k: s[k] for k in e["transferts"]}))
    return sortie


def _plus_long(code: str, regles: dict):
    return next((regles[code[:n]] for n in range(len(code), 0, -1) if code[:n] in regles), None)


@cache
def _soldes(etage: str) -> dict[str, dict[str, float]]:
    """For each member, what each account received less what it paid, the entries that only move amounts inside taken off."""
    sortie: dict[str, dict[str, float]] = {}
    for x in dossier(etage).lire_table("balances"):
        net = float(x["c"] or 0) - float(x["oc"] or 0) - float(x["d"] or 0) + float(x["od"] or 0)
        sortie.setdefault(x["ident"], {})[x["compte"]] = net
    return sortie


def _solde(comptes: dict[str, float], prefixes: list[str], signe: int) -> float:
    return signe * sum(v for k, v in comptes.items() if k.startswith(tuple(prefixes)))


def miroir_voisins(etage: str, voisin: str) -> dict[str, dict[str, tuple[float, float]]]:
    """By kind then by the code members of both levels share: what the other level says it pays, what this one says it gets."""
    ici, la, sortie = _soldes(etage), _soldes(voisin), {}
    for sorte, f in fiche_etage(etage)["voisins"][voisin].items():
        sortie[sorte] = {
            k: (_solde(la.get(k, {}), f["verse"], -1), _solde(ici.get(k, {}), f["recu"], 1)) for k in sorted({*ici, *la})
        }
    return sortie


def membres_par_plan(etage: str) -> list[Membre]:
    """Members whose accounts follow a chart of accounts: the level's file names the chart's rules and how to read them.

    The frozen table has, for each member and account, what was debited and credited and, of those, the entries that
    only move amounts inside the budget, which are taken off. The longest prefix of an account gives its rule: its name,
    its kind of operation, whether it is a receipt or a payment, and who the other party is.
    """
    e, d = fiche_etage(etage), dossier(etage)
    noms = {x["ident"]: x["nom"] for x in d.lire_table("membres")}
    voisins, comptes = e.get("voisins", {}), _soldes(etage)
    sortie = [
        Membre(
            noms[k].removeprefix(e.get("prefixe", "")),
            m["recettes"],
            m["depenses"],
            m["remboursement"],
            {s: m[s] for s in e["transferts"]},
            voisins={v: {s: _solde(comptes[k], f["recu"], 1) for s, f in x.items() if f["courant"]} for v, x in voisins.items()},
            cle=k,
        )
        for k, m in additionner_par_plan(e, d.lire_table("balances")).items()
    ]
    return sorted(sortie, key=lambda m: m.nom)


def additionner_par_plan(e: dict, lignes: Iterable[dict[str, str]]) -> dict[str, dict[str, float]]:
    """For each `ident`, receipts, spending, principal repaid and each kind of transfer, by the chart the level names."""
    plan = e["plan"]
    chemin = RACINE / plan["regles"]
    regles = Dossier(chemin.parent).toml(chemin.name)
    sortes = {detail: sorte for sorte, details in e["transferts"].items() for detail in details}
    hors_dette = tuple(e["dette"]["hors_remboursement"])
    sommes: dict[str, dict[str, float]] = {}
    for x in lignes:
        m = sommes.setdefault(
            x["ident"], {"recettes": 0.0, "depenses": 0.0, "remboursement": 0.0} | dict.fromkeys(e["transferts"], 0.0)
        )
        compte = x["compte"]
        debit, credit = float(x["d"] or 0) - float(x["od"] or 0), float(x["c"] or 0) - float(x["oc"] or 0)
        # Principal repaid: what is paid back on the debt accounts, the accounts the file leaves out aside.
        if compte.startswith(e["dette"]["comptes"]) and not compte.startswith(hors_dette):
            m["remboursement"] += debit
        if compte[0] not in plan["classes"] or _plus_long(compte, regles["hors_flux"]) or not (debit or credit):
            continue
        regle = _plus_long(compte, regles["comptes"])
        if regle is None or regle["operation"] in plan["capital"]:
            continue
        sens = regle.get("sens", "depense" if compte[0] in plan["classes_de_depense"] else "recette")
        if sens != "recette":
            m["depenses"] += debit - (0 if sens == "deux" else credit)
        if sens != "depense":
            recu = credit - (0 if sens == "deux" else debit)
            m["recettes"] += recu
            if regle.get("autre") == plan["au_dessus"] and regle["nom"] in sortes:
                m[sortes[regle["nom"]]] += recu
    return sommes


def ecarts_au_total(etage: str) -> dict[str, float]:
    """Members added up less the line the source gives for all of them together, sum by sum."""
    e = fiche_etage(etage)
    ensemble = e["lecture"].get("ensemble")
    par_membre = _par_membre(etage, e["lecture"]["groupe"])
    if ensemble not in par_membre:
        return {}
    tout = _sommes(e, par_membre[ensemble])
    un_a_un = [_sommes(e, codes) for cle, codes in par_membre.items() if cle != ensemble]
    return {f"{nom}, tous les membres": sum(x[nom] for x in un_a_un) - tout[nom] for nom in tout}


def miroir(etage: str) -> dict[str, tuple[float, float]] | None:
    """For each member, what the level above says it pays it and what the member says it gets from it."""
    e = fiche_etage(etage)
    if "miroir_codes" not in e:
        return None
    m, noms = e["miroir_codes"], _noms(e)
    payes = _par_membre(etage, m["groupe"])
    return {
        noms[cle]: (sum(payes.get(cle, {}).values()), sum(codes.get(k, 0.0) for k in e["transferts"][m["sorte"]]))
        for cle, codes in sorted(_par_membre(etage, e["lecture"]["groupe"]).items())
        if cle != e["lecture"].get("ensemble")
    }


if __name__ == "__main__":
    for nom in sys.argv[1:]:
        extraire(nom)
        print(f"{nom}: {len(membres(nom))} membres figés dans {RACINE / nom / 'extraits'}")
