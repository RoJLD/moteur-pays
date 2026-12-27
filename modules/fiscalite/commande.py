"""`python lancer.py fiscalite`: declare, pay, correct, contest a tax, and bring goods in.

python lancer.py fiscalite                      # the taxes it knows, and the examples, all invented
python lancer.py fiscalite entreprise           # one example, event by event
python lancer.py fiscalite colis                # what a parcel owes
python lancer.py fiscalite tirage               # which returns to check, and what a random draw tells
python lancer.py fiscalite controles            # against the worked examples that administrations publish
python lancer.py fiscalite chemin/fichier.toml  # your own file, in the format of modules/fiscalite/exemples/
"""

import random
import tomllib
from datetime import date
from pathlib import Path

from modules.dette_publique.scenarios import RACINE
from modules.fiscalite.compte import Compte, flux
from modules.fiscalite.controle import CONTROLES, auditer, bilan, choisir, lire_ciblage, mesurer
from modules.fiscalite.douane import Importation, Marchandise, liquider, lire_douane
from modules.fiscalite.epreuves import epreuves
from modules.fiscalite.impots import IMPOTS, lire_impot
from modules.reglement import construire
from modules.regles.commande import montant

EXEMPLES = Path(__file__).parent / "exemples"
GESTES = {
    "declarer": "déclare", "emettre": "avis envoyé", "payer": "paie", "mettre_en_demeure": "mise en demeure de déclarer",
    "proposer": "rectification proposée", "proroger": "demande plus de temps", "observer": "répond à la rectification",
    "repondre_observations": "réponse de l'administration", "recouvrer": "impôt rectifié demandé", "relancer": "relance",
    "commander": "mise en demeure de payer", "etaler": "échéancier", "reclamer": "réclamation", "decider": "réponse à la réclamation",
    "degrever": "dégrèvement", "remettre": "remise", "rembourser": "remboursement",
}  # fmt: skip


def jouer(fiche: dict) -> Compte:
    """Play the events of a file, in order."""
    if inconnus := set(fiche) - {"nom", "jour", "impots", "gestes"}:
        raise ValueError(f"unknown fields: {', '.join(sorted(inconnus))}")
    compte = Compte(fiche["nom"], {code: lire_impot(RACINE / f) for code, f in fiche["impots"].items()})
    for g in fiche["gestes"]:
        if set(g) != {"jour", "geste", "avec"} or g["geste"] not in GESTES:
            raise ValueError(f"an event has `jour`, `geste` among {', '.join(GESTES)}, and `avec`: {g}")
        getattr(compte, g["geste"])(g["jour"], **g["avec"])
    return compte


def _raconter(fiche: dict) -> None:
    compte, jour = jouer(fiche), fiche["jour"]
    print(f"{fiche['nom']}\n")
    for g in fiche["gestes"]:
        a = g["avec"]
        ou = a.get("creance") or (f"{compte.impots[a['code']].nom}, {a['periode']}" if "periode" in a else a.get("code", ""))
        suite = [montant(a[k]) + " €" for k in ("montant", "annule") if k in a] + [a[k] for k in ("motif", "texte") if k in a]
        print(f"  {g['jour']:%d/%m/%Y}  {GESTES[g['geste']]} ({ou})" + (" : " + ", ".join(suite) if suite else ""))
    print(f"\nAu {jour:%d/%m/%Y}")
    for s in compte.situations(jour):
        c = s.creance
        print(
            f"  {c.code}  {compte.impots[c.cle[0]].nom}, {c.cle[1]}, {c.origine} : impôt {montant(s.droits)} €, "
            f"majorations {montant(s.majorations)} €, intérêts {montant(s.interets)} €, payé {montant(s.paye)} €, "
            f"remis {montant(s.remis)} €, reste {montant(s.reste)} €"
        )
        if s.reste:
            print(f"       à payer au plus tard le {c.limite:%d/%m/%Y}, prescrit après le {compte.prescription(c.code):%d/%m/%Y}")
    for code, periode in dict.fromkeys(e["cle"] for e in compte.evenements if "cle" in e):
        if trop := compte.trop_verse(code, periode, jour):
            print(f"  À rendre sur {compte.impots[code].nom}, {periode} : {montant(trop)} €")
    print("\n" + ", ".join(f"{k} {montant(v)} €" for k, v in bilan([compte], jour).items()))
    for c in auditer([compte], jour):
        print(f"  À voir par un contrôle interne : {c.quoi}")
    for x in flux([compte]):
        print(f"Au grand livre de {x.annee}, {x.de} vers {x.vers}, {x.detail} : {montant(round(x.montant * 1e6, 2))} €")
    verifier = dict.fromkeys(v for i in compte.impots.values() for v in i.calcul.a_verifier)
    print("\nÀ vérifier par une personne :\n" + "\n".join(f"  {v}" for v in verifier))


def _importer(fiche: dict) -> None:
    regles, i = lire_douane(RACINE / fiche["regles"]), dict(fiche["importation"])
    i["marchandises"] = tuple(construire(Marchandise, m, "marchandises") for m in i["marchandises"])
    x = liquider(regles, construire(Importation, i, "importation"))
    print(f"{fiche['nom']}\n\n" + "\n".join(f"  {ligne}" for ligne in x.detail))
    print(f"\nDroits de douane : {montant(x.droits)} €")
    for nom, m in x.forfaits.items():
        print(f"{nom} : {montant(m)} €")
    print(
        f"TVA sur {montant(x.base_tva)} € : {montant(x.tva)} €"
        + ("" if x.tva_a_la_douane else ", à écrire sur la déclaration de TVA")
    )
    print(f"À payer à la douane : {montant(x.a_payer)} €")
    print("\nÀ vérifier par une personne :\n" + "\n".join(f"  {v}" for v in x.a_verifier))


def population(n: int = 2000, graine: int = 1) -> tuple[dict[str, dict], dict[str, float]]:
    """Invented firms, one in eight hiding sales, and what a check would find in each."""
    r = random.Random(graine)
    dossiers, manque = {}, {}
    for k in range(n):
        ventes, cache = round(r.lognormvariate(12, 0.8)), r.random() < 0.125
        part = r.uniform(0.05, 0.5) if cache else 0.0
        dossiers[f"E{k:04}"] = {
            "ventes": round(ventes * (1 - part)), "achats": round(ventes * r.uniform(0.55, 0.75)), "marge_du_metier": 0.35,
            "encaissements": round(1.2 * ventes * r.uniform(0.9, 1.05)), "mois_en_credit": r.randrange(12) if r.random() < 0.1 else 0,
            "declarations_en_retard": r.randrange(6) if r.random() < 0.15 else 0,
        }  # fmt: skip
        manque[f"E{k:04}"] = round(0.2 * ventes * part)
    return dossiers, manque


def _tirer() -> None:
    dossiers, manque = population()
    ciblage = lire_ciblage(CONTROLES / "exemple-tva.toml")
    choix = choisir(ciblage, dossiers, 400, "graine publiée d'avance", date(2026, 12, 31))
    m = mesurer(choix, manque, len(dossiers))
    print(
        f"{ciblage.nom} ({ciblage.source})\n\n{len(dossiers)} entreprises inventées, {len(choix)} contrôles. Les premières choisies :"
    )
    for c in [c for c in choix if not c.au_hasard][:3]:
        print(f"  {c.code} : {' ; '.join(c.raisons)}")
    print(f"\nTrouvé par contrôle : {montant(round(m.cible))} € pour les choisies, {montant(round(m.au_hasard))} € au hasard")
    print(f"TVA qui manque chez toutes : {montant(sum(manque.values()))} €")
    print(f"  estimée par le tirage au hasard : {montant(round(m.manque))} €, à {montant(round(m.marge))} € près")
    print("  cette marge est tenue 171 fois sur 200 tirages, et non 190 : quelques gros montants pèsent trop")
    print(f"  si toutes ressemblaient aux contrôlées : {montant(round(m.trompeur))} €, ce qui trompe")


def _controler() -> int:
    bons = 0
    essais = epreuves()
    for e in essais:
        bons += e.tenu
        print(
            f"{'ok ' if e.tenu else 'NON'}  {e.nom} : publié {montant(e.publie)}, obtenu {montant(e.obtenu)}\n       {e.source}"
        )
    print(f"\n{bons} sur {len(essais)}. Ces exemples vérifient le calcul, pas que les règles sont complètes")
    return 0 if bons == len(essais) else 1


def lancer_fiscalite(options: list[str]) -> int:
    if not options:
        print(__doc__)
        print("Impôts :\n" + "\n".join(f"  {f.stem} : {lire_impot(f).nom}" for f in sorted(IMPOTS.glob("*.toml"))))
        print("Exemples : " + ", ".join(sorted(f.stem for f in EXEMPLES.glob("*.toml"))))
        return 0
    if len(options) > 1:
        print(__doc__)
        return 2
    if options == ["controles"]:
        return _controler()
    if options == ["tirage"]:
        _tirer()
        return 0
    chemin = Path(options[0]) if options[0].endswith(".toml") else EXEMPLES / f"{options[0]}.toml"
    if not chemin.exists():
        print(f"Fichier introuvable : {chemin}")
        return 2
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    (_importer if "importation" in fiche else _raconter)(fiche)
    return 0
