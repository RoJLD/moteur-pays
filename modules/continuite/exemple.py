"""The invented municipality of `modules/commune` is attacked: three weeks and a half on paper, then everything is typed in."""

import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from modules.commune.commune import Commune
from modules.commune.exemple import COMPTABLE, MAIRE, SECRETAIRE, d, premiere_annee
from modules.continuite.boitier import Boitier, controler, fabriquer, relire
from modules.continuite.crise import NORMAL, PAPIER, Crise, periode_a_refaire
from modules.continuite.regles import lire_regles_continuite
from modules.continuite.reprise import Cahier, Reprise, ressaisir

ETE, HIVER = timezone(timedelta(hours=2)), timezone(timedelta(hours=1))
NOMS = {
    "enfant-1": "Ange Exemple", "enfant-2": "Lior Exemple", "enfant-3": "Mika Exemple", "famille-1": "Famille A",
    "famille-2": "Famille B", "agent-voirie": "Jo Exemple", SECRETAIRE: "Dany Exemple", COMPTABLE: "Trésorerie d'exemple",
}  # fmt: skip
NAISSANCE = {
    "nom": "Exemple", "prenoms": "Swann", "sexe": "masculin", "naissance": d(10, 5), "heure": "23:10", "lieu": "Commune d'exemple",
}  # fmt: skip
FICHES = [
    ("presences", d(10, 5), SECRETAIRE, {"service": "cantine", "presents": ["enfant-1", "enfant-2", "enfant-3"]}),
    ("courrier", d(10, 6), SECRETAIRE, {"correspondant": "habitant-7", "objet": "Demande de copie d'acte", "service": "Accueil"}),
    ("acte", d(10, 7), "elu-02", {"registre": "naissance", "numero": "N-2026-0002", "valeurs": NAISSANCE}),
    ("decision", d(10, 8), MAIRE, {"objet": "Fermeture d'un chemin", "articles": ["Le chemin du Lavoir est fermé."], "numero": "ARR-2026-001"}),
    ("annulee", d(10, 8), SECRETAIRE, {"motif": "Tache d'encre"}),
    ("presences", d(10, 8), SECRETAIRE, {"service": "cantine", "presents": ["enfant-1", "enfant-3"]}),
    ("facture", d(10, 12), MAIRE, {
        "sens": "depense", "compte": "60632", "montant": "86.40", "tiers": "Quincaillerie d'exemple", "objet": "Cadenas et ramettes", "piece": "F-118",
    }),
    ("paie", d(10, 27), SECRETAIRE, {"mois": d(10, 1), "verses": {"contrat-1": "1500.00"}, "paye_par": COMPTABLE, "compte": "515"}),
]  # fmt: skip


def cahier(code: str = "2026-10-05") -> Cahier:
    return Cahier(
        code, tuple({"numero": n, "genre": g, "jour": j, "auteur": a, "contenu": c} for n, (g, j, a, c) in enumerate(FICHES, 1))
    )


def avant() -> Commune:
    c, _ = premiere_annee()
    c.comptes.ordonner(d(9, 30), "recette", "73111", 100000, "etat", "Impôts locaux", "État 1259", MAIRE)
    for mois in (7, 8, 9):  # wages are paid late, to keep the example in order
        c.payer_agents(d(10, 1), d(mois, 1), SECRETAIRE)
    for f in list(c.comptes.factures.values()):
        if f.reste and (f.sens == "depense" or f.tiers == "etat"):
            c.comptes.regler(d(10, 1), f.numero, "515", COMPTABLE)
    return c


def mener_la_crise() -> Crise:
    """The log, from the Monday morning to the last service back."""

    def le(mois: int, jour: int, heure: int, minute: int = 0) -> datetime:
        return datetime(2026, mois, jour, heure, minute, tzinfo=HIVER if (mois, jour) >= (10, 25) else ETE)

    k = Crise(lire_regles_continuite("fr-commune"))
    k.constater(le(10, 5, 8, 10), "Fichiers illisibles, demande de rançon à l'écran", SECRETAIRE)
    k.faire(le(10, 5, 8, 20), "isoler", "Câbles réseau et box débranchés", SECRETAIRE)
    k.faire(le(10, 5, 8, 30), "alerter", "Prestataire et maire au téléphone", SECRETAIRE)
    k.faire(le(10, 5, 8, 35), "proteger", "Boîtier au coffre, disque débranché", SECRETAIRE)
    k.basculer(le(10, 5, 9), "etat_civil", PAPIER, SECRETAIRE)
    k.basculer(le(10, 5, 11), "enfance", PAPIER, SECRETAIRE)
    k.faire(le(10, 5, 14), "preuves", "Photos des écrans, journaux copiés", SECRETAIRE)
    k.faire(le(10, 5, 15), "aide", "Dossier ouvert auprès de 17Cyber", MAIRE)
    k.faire(le(10, 5, 17), "habitants", "Affiche à la porte et message aux écoles", MAIRE)
    for service in ("decisions", "accueil"):
        k.basculer(le(10, 5, 17, 30), service, PAPIER, SECRETAIRE)
    k.faire(le(10, 6, 10), "plainte", "Plainte n° d'exemple 1", MAIRE)
    k.faire(le(10, 7, 9), "cnil", "Notification initiale, à compléter", MAIRE)
    for service in ("paie", "factures"):
        k.basculer(le(10, 8, 9), service, PAPIER, SECRETAIRE)
    k.faire(le(10, 28, 9), "acces", "Machines réinstallées, mots de passe changés", MAIRE)
    for service in k.regles.services:
        k.basculer(le(10, 30, 12), service.code, NORMAL, SECRETAIRE)
    k.clore(le(10, 30, 17), MAIRE)
    return k


def derouler(ou: Path) -> tuple[Boitier, Crise, Reprise]:
    b = fabriquer(
        avant(), ou, d(10, 2), "exemple-fr-commune", nom="Commune d'exemple", noms=NOMS,
        contacts={"informatique": "00 00 00 00 01", "comptable": "00 00 00 00 02"},
    )  # fmt: skip
    commune, regles = relire(b.dossier)
    return b, mener_la_crise(), ressaisir(commune, cahier(), regles, d(10, 30), SECRETAIRE)


def lancer_continuite(options: list[str]) -> int:
    if options and options[0] in ("controler", "reprendre"):
        from modules.continuite.commande import lancer

        return lancer(options)
    if len(options) > 1:
        raise SystemExit("Usage : python lancer.py continuite [dossier où garder le boîtier d'exemple]")
    if options:
        return _raconter(Path(options[0]))
    with tempfile.TemporaryDirectory() as ou:
        return _raconter(Path(ou))


def _raconter(ou: Path) -> int:
    b, crise, reprise = derouler(ou)
    print("# Une commune inventée, attaquée le lundi 5 octobre 2026\n")
    print(f"Boîtier fait le {b.jour:%d/%m/%Y} : {b.dossier}\nEmpreinte à noter sur papier : {b.empreinte}")
    print("Contrôle : " + (". ".join(controler(b.dossier, b.empreinte, date(2026, 10, 5))) or "rien à signaler"))
    print(periode_a_refaire(b.jour, crise.constatee) + "\n")
    print(crise.recit(crise.finie))
    print("Fiches papier saisies le 30/10/2026 :")
    for x in (*reprise.faites, *reprise.refus):
        print(f"- {x}")
    if reprise.suites:
        print("\nÀ régler à la main :\n- " + "\n- ".join(reprise.suites))
    c = reprise.commune
    print("\nLa commune est de nouveau à jour. Ce qui l'attend :")
    for limite, tache in c.a_faire(d(10, 30)):
        print(f"- {tache}{f', avant le {limite:%d/%m/%Y}' if limite else ''}")
    return 0
