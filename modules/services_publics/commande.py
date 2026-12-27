"""`python lancer.py services`: who pays for a public service, what it leaves, and what a price rise would bring.

python lancer.py services                                        # every service of the example area, year by year accounts
python lancer.py services trouver=3 elasticite=-0.2              # the price rise that brings 3 more million a year
python lancer.py services facture tests/services/eau.toml        # one bill, and the votes behind it
"""

import tomllib
from datetime import date
from pathlib import Path

from modules.reglement import Irregularite
from modules.regles.calcul import Calcul, lire_situation
from modules.regles.commande import expliquer, montant
from modules.services_publics.abonnement import ENTITE, QUI, lire_service
from modules.services_publics.comptes import RECETTES, Comptes

ORIGINES = {"usagers": "usagers", "taxe": "taxe", "subventions": "aides", "autres": "autres"}


def tableau(services: list[Comptes]) -> str:
    lignes = [
        f"{'M€':<32}{'recettes':>10}" + "".join(f"{ORIGINES[r]:>10}" for r in RECETTES) + f"{'dépenses':>10}{'épargne':>10}"
    ]
    for s in sorted(services, key=lambda x: -x.recettes):
        parts = "".join(f"{100 * s.part(r):>8.0f} %" for r in RECETTES)
        lignes.append(f"{s.nom:<32}{s.recettes / 1e6:>10.1f}{parts}{s.depenses / 1e6:>10.1f}{s.epargne / 1e6:>10.1f}")
    return "\n".join(lignes).replace(".", ",")


def presenter_facture(chemin: Path) -> str:
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    champs = {"service", "debut", "fin", "quantite"}
    if not champs <= set(fiche) <= champs | {"donnees"} or any(type(fiche[x]) is not date for x in ("debut", "fin")):
        raise ValueError(f"{chemin.name}: needs {', '.join(sorted(champs))}, and may hold `donnees`")
    if fiche["fin"] <= fiche["debut"] or fiche["quantite"] < 0:
        raise ValueError(f"{chemin.name}: `fin` follows `debut`, and `quantite` is not negative")
    s, donnees = lire_service(chemin.parent / fiche["service"]), fiche.get("donnees", {})
    periodes = s.periodes(fiche["debut"], fiche["fin"])
    parts = s.montants(fiche["debut"], fiche["fin"], fiche["quantite"], donnees)
    lignes = [f"{s.nom}, du {fiche['debut']:%d/%m/%Y} au {fiche['fin']:%d/%m/%Y}, {montant(fiche['quantite'])} {s.unite}", ""]
    lignes += [f"  {s.loi.regles[r].nom} : {montant(x)} €" for r, x in parts.items()]
    lignes += [f"  Total : {montant(round(sum(parts.values()), 2))} €", ""]
    if len(periodes) > 1:
        coupures = ", ".join(f"{a:%d/%m/%Y}" for a, _ in periodes[1:])
        lignes += [f"Le tarif change le {coupures} : la consommation est répartie selon les jours", ""]
    # The latest prices, for one whole year of the same use.
    jour = periodes[-1][0]
    annuel = {ENTITE: {QUI: donnees | {s.quantite: fiche["quantite"], s.duree: 1}}}
    calcul = Calcul(s.loi, lire_situation(s.loi, annuel), jour)
    lignes.append(f"Calcul pour une année entière au tarif du {jour:%d/%m/%Y} :")
    vus: set = set()
    lignes += [f"  {x}" for p in s.parts for x in expliquer(calcul, p.regle, QUI, vus=vus)]
    if s.a_verifier:
        lignes += ["", "À vérifier :", *(f"  {x}" for x in s.a_verifier)]
    return "\n".join(lignes)


def lancer_services(options: list[str]) -> int:
    try:
        if options[:1] == ["facture"] and len(options) == 2:
            print(presenter_facture(Path(options[1])))
            return 0
        reglages = {k: float(v) for k, v in (o.split("=", 1) for o in options)}
        if set(reglages) - {"trouver", "elasticite"}:
            raise ValueError("unknown option")
    except Irregularite as e:
        print(e)
        return 1
    except ValueError as e:
        print(f"{e}\n{__doc__}")
        return 2
    from packs.fr.services import lire

    services = list(lire("angers-loire-metropole")[0].values())
    print(f"Services d'Angers Loire Métropole, {services[0].annee}\n\n{tableau(services)}")
    print("\nL'épargne est ce que l'année laisse avant de rembourser les emprunts et d'investir")
    if trouver := reglages.get("trouver"):
        elasticite = reglages.get("elasticite", 0.0)
        print(
            f"\nPour trouver {montant(trouver)} M€ de plus par an auprès des usagers (réaction supposée : {montant(elasticite)}) :"
        )
        for s in services:
            if s.postes.get("usagers", 0.0) > abs(trouver) * 1e6:
                print(f"  {s.nom} : {f'{100 * s.hausse(trouver * 1e6, elasticite):+.1f}'.replace('.', ',')} % sur le tarif")
    return 0
