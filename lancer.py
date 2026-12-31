"""One command for everything: a scenario file, the checks, or the exploration screen.

python lancer.py scenarios/hausse-des-taux.toml
python lancer.py controles
python lancer.py ecran
python lancer.py pays
python lancer.py regles tests/regles/cas.toml   # dated rules applied to one case (see modules/regles/commande.py)
python lancer.py cas-types       # France's own rules applied to typical households (see modules/regles/cas_types.py)
python lancer.py droit tests/demarches/prime-parent-seul.toml  # what a request entitles to (see modules/demarches/commande.py)
python lancer.py urbanisme tests/urbanisme/maison.toml  # may this be built, what to ask, what tax (see modules/urbanisme/commande.py)
python lancer.py services        # who pays for water, waste and transport, and one bill (see modules/services_publics/commande.py)
python lancer.py cout            # what a change of rules costs, and who gains (see modules/foyers/README.md)
python lancer.py branches        # who depends on whom, in 38 branches (see modules/branches/commande.py)
python lancer.py circuit         # what a measure does once everyone has reacted (see modules/circuit/commande.py)
python lancer.py dsge            # the same measures when everyone looks ahead (see modules/dsge/commande.py)
python lancer.py generations     # pensions, care and debt until 2070, and who pays (see modules/generations/commande.py)
python lancer.py pauvrete        # who is poor, and what new rules do to poverty and inequality (see modules/foyers)
python lancer.py prospective     # France in 2070 under several climates, populations and productivities (see modules/prospective)
python lancer.py faillites       # which shock makes firms fail, and how far it travels (see modules/faillites/commande.py)
python lancer.py monde           # several countries linked by trade (see modules/monde/commande.py)
python lancer.py etages          # regions under the State: what a cut of grants does to each (see modules/etages)
python lancer.py biens_communs   # what no country owns: the carbon budget and who uses it (see modules/biens_communs)
python lancer.py equilibre       # which branches grow or shrink once prices have moved (see modules/equilibre/commande.py)
python lancer.py territoires     # which departments win or lose (see modules/territoires/commande.py)
python lancer.py menages         # who gains and who loses, by income and family (see modules/menages/commande.py)
python lancer.py reforme         # one file for a reform: cost, winners and losers, activity, debt (see reformes/README.md)
python lancer.py association     # an invented association over a year (see modules/association/README.md)
python lancer.py cooperative     # an invented cooperative shop over a year (see modules/cooperative/README.md)
python lancer.py institution     # an invented café made only from a file of rules (see modules/institution/README.md)
python lancer.py agents          # staff, pay, goods and letters of two invented employers (see modules/agents/README.md)
python lancer.py commune         # an invented municipality: council, budget, canteen, civil registers (see modules/commune/README.md)
python lancer.py continuite      # an invented municipality under a cyberattack: its box, three weeks on paper, back to normal
python lancer.py collectivites   # three invented communes, their grouping, and the prefecture that reads their acts (France, 2026)
python lancer.py dotations       # who gains and who loses, commune by commune, when the State's grants move (France)
python lancer.py dotations formule   # the same grants by the law's own formula
python lancer.py organisations   # who belongs, pays and decides in the UN, IMF, EU, NATO, WTO (see modules/organisations/commande.py)
python lancer.py aide_commerce   # development aid, embargoes, tariffs and trade agreements (see modules/aide_commerce/commande.py)
python lancer.py traites         # who promised what, and who keeps it (see modules/traites/commande.py)
python lancer.py comptes         # budget and books of a small institution (see modules/comptabilite/README.md)
python lancer.py fiscalite       # declare, pay, correct and contest a tax, bring goods in (see modules/fiscalite/README.md)
python lancer.py plans                       # every recovery plan under every school of thought
python lancer.py plans choc-de-taux          # the same in another world of hypotheses/mondes/
python lancer.py evaluation      # what a reform promised and what was observed (see modules/evaluation/commande.py)
python lancer.py attentes        # what we expected of the public accounts, frozen, and what came out (see modules/attentes/README.md)
python lancer.py attentes figer  # freeze what we expect of the State's next monthly budget
python lancer.py transparence    # interests, meetings and lobbying, on invented people (see modules/transparence/commande.py)
python lancer.py regalien        # justice, police, rescue, defence, diplomacy, asylum (see modules/regalien/commande.py)
python lancer.py etat            # what a State needs to run: staff, buildings, IT projects (see modules/etat/commande.py)
python lancer.py achats          # purchases, contracts and grants, up to the payment (see modules/achats/commande.py)
python lancer.py modeles                     # the same shocks as the official models
python lancer.py liens           # what is not linked yet, found in the code and the data (see modules/liens/README.md)
python lancer.py atlas
python lancer.py carte           # the map of money flows, tax by tax

The screen holds every country and every settings file. Add a country code (fr, de, it, us, jp, kr, br) to run a scenario or the checks on that country: python lancer.py controles us
Add a settings file to change how debt is defined or a country's assumptions:
python lancer.py pays parametres/base-maastricht.toml
"""

import sys
import tomllib
from pathlib import Path

from modules.dette_publique.controles import bilan, controler, mention
from modules.dette_publique.dynamique import Reglages, projeter
from modules.dette_publique.parametres import ORIGINE, PERIMETRES, Parametres, lire_parametres
from modules.dette_publique.scenarios import RACINE, au_taux_du_marche, base, charger_pack, lancer, multiplicateurs
from modules.dette_publique.vieillissement import avec_vieillissement

PAYS = sorted(p.parent.name for p in (RACINE / "packs").glob("*/pack.py"))
SIGNES = {"ok": "passe", "echec": "ÉCHOUE", "absent": "à venir", "partiel": "incomplet"}


def _pourcent(x: float, unite: str = "%", signe: bool = False) -> str:
    return f"{100 * x:{'+' if signe else ''}.1f} {unite}".replace(".", ",")


def afficher_scenario(chemin: Path, pays: str, p: Parametres) -> None:
    r = lancer(chemin, pays, p)
    print(f"{charger_pack(pays).NOM} : {r.nom}")
    propre = pays == tomllib.loads(chemin.read_text(encoding="utf-8"))["pack"]
    note = (
        f"Hypothèse écrite avant l'essai : {r.hypothese}"
        if propre
        else "Scénario écrit pour un autre pays, appliqué ici pour comparer"
    )
    print(f"{note}\n")
    print("Dette publique en % du PIB, arrondie au point")
    noms = multiplicateurs()
    colonnes = {"Fil de l'eau": r.reference}
    if r.reglages.effort:
        colonnes |= {noms[k]["nom"]: v for k, v in r.par_multiplicateur.items()}
    elif r.reglages.taux or r.reglages.croissance:
        colonnes[r.nom] = r.par_multiplicateur["central"]
    print("Année  " + "  ".join(f"{c:>12}" for c in colonnes))
    for i, a in enumerate(r.reference):
        print(f"{a.annee}   " + "  ".join(f"{100 * t[i].ratio:>{max(12, len(c))}.0f}" for c, t in colonnes.items()))
    if m := au_taux_du_marche(pays, p=p):
        fin, au_marche = r.reference[-1], projeter(base(pays, p=p)[0], m.trajectoire)[-1]
        suppose = base(pays, p=p)[1].taux_long[-1]
        print(
            f"\nFil de l'eau au taux du marché de {m.mois[5:]}/{m.mois[:4]}, {_pourcent(m.taux)} au lieu de {_pourcent(suppose)} "
            f"dès {m.des} : {100 * au_marche.ratio:.0f} % en {fin.annee}, soit {_pourcent(au_marche.ratio - fin.ratio, 'pt', signe=True)}"
        )

    if vieux := avec_vieillissement(pays, p=p):
        fin = r.reference[-1]
        print(
            f"Fil de l'eau avec le vieillissement, si rien n'est fait : {100 * vieux[-1].ratio:.0f} % en {fin.annee}, "
            f"soit {_pourcent(vieux[-1].ratio - fin.ratio, 'pt', signe=True)}"
        )


def afficher_controles(controles) -> None:
    for c in controles:
        juge = {"source": "compare des chiffres publiés entre eux", "calcul": "juge le calcul"}[c.origine]
        print(f"\n[{SIGNES[c.etat]}] {c.nom} ({juge})")
        for x in c.lignes:
            print(
                f"  {SIGNES[x.etat]:>8}  {x.objet} : attendu {x.attendu}, obtenu {x.obtenu}" + (f". {x.note}" if x.note else "")
            )


def afficher_parametres(p: Parametres) -> None:
    print(f"Réglages : {p.nom}")
    if p.raison:
        print(p.raison)
    if p.perimetre:
        print(f"Dette comptée partout : {PERIMETRES[p.perimetre]}")
    print()


def afficher_pays(p: Parametres) -> None:
    """The same calculations for every country, side by side."""
    print("Dette publique en % du PIB, sans nouvel effort budgétaire")
    if not p.perimetre:
        print("La dette n'est pas comptée pareil partout. Même définition : parametres/base-maastricht.toml")
    print(f"\n{'':14}{'2015':>7}{'2025':>7}{'2030':>7}{'2035':>7}{'2035, taux +1 pt':>19}  Définition   Contrôles réussis")
    for code in PAYS:
        pack = charger_pack(code)
        if not p.disponible(pack):
            print(f"{pack.NOM:14}  sa dette n'est pas publiée avec cette définition")
            continue
        perimetre = p.perimetre_de(pack)
        ratios, (depart, t) = pack.charger(perimetre).ratios, base(code, p=p)
        reference = {a.annee: 100 * a.ratio for a in projeter(depart, t)}
        choc = 100 * projeter(depart, t, Reglages(debut=2027, taux=0.01))[-1].ratio
        nombres = "".join(f"{x:7.0f}" for x in (100 * ratios[2015], 100 * ratios[2025], reference[2030], reference[2035]))
        reussis = sum(c.etat == "ok" for c in controler(code))
        print(f"{pack.NOM:14}{nombres}{choc:19.0f}  {perimetre:12} {reussis} sur 4")


def afficher_recul() -> None:
    """How far the debt strays from its deficits, tried on every past year."""
    from modules.dette_publique.recul import recul
    from modules.dette_publique.scenarios import AVOIRS, avoirs, passe, pour_essai

    colonnes = {
        "deficit_seul": "Déficit seul", "rythme_recent": "Rythme récent", "depots_gardes": "Dépôts gardés",
        "prets_gardes": "Prêts gardés", "les_deux": "Les deux",
    }  # fmt: skip
    print("Erreur moyenne sur la dette, en points de PIB, si l'on avait connu la croissance et les déficits à l'avance.")
    print("Une vraie prévision se trompe davantage : elle ignore aussi ces deux-là.\n")
    print(f"{'':14}" + "".join(f"{x:>16}" for x in colonnes.values()))
    print(f"{'':14}" + f"{'3 ans':>9}{'5 ans':>7}" * len(colonnes) + f"{'essais à 5 ans':>17}")
    for code in PAYS:
        apu, parts = passe(code), pour_essai({cle: avoirs(code, i) for cle, i in AVOIRS.items()})
        trois, cinq = (recul(apu, h, parts) for h in (3, 5))
        valeurs = "".join(f"{trois[c].ecart_moyen:9.1f}{cinq[c].ecart_moyen:7.1f}" for c in colonnes).replace(".", ",")
        print(f"{charger_pack(code).NOM:14}{valeurs}{cinq['deficit_seul'].essais:>17}")
    print("\nRythme récent : ce que la dette a pris en plus du déficit, en moyenne sur les cinq années d'avant.")
    print(
        "Dépôts et prêts gardés : ils gardent leur poids dans l'économie, donc l'État emprunte pour les faire grandir avec elle."
    )
    print("Les essais se chevauchent et sont peu nombreux : c'est un ordre de grandeur.")


def afficher_ecarts() -> None:
    """What separates each country's debt from the IMF's, cause by cause."""
    from modules.dette_publique.ecarts import ecart_au_fmi

    print("Dette publique au bout des prévisions du FMI, en % du PIB, et ce qui l'éloigne de la nôtre, en points.\n")
    print(f"{'':14}{'Année':>7}{'Ici':>8}{'FMI':>8}{'Départ':>9}{'Croissance':>12}{'Déficit':>9}{'Hors déficit':>14}")
    for code in PAYS:
        if e := ecart_au_fmi(code):
            causes = f"{e.depart:+9.1f}{e.croissance:+12.1f}{e.deficit:+9.1f}{e.hors_deficit:+14.1f}"
            print(f"{charger_pack(code).NOM:14}{e.annee:>7}" + f"{e.ici:8.1f}{e.fmi:8.1f}{causes}".replace(".", ","))
    print("\nUne cause au-dessus de zéro met notre dette au-dessus de celle du FMI. Leur somme est l'écart.")
    print("Hors déficit : ce que l'État emprunte pour placer, prêter ou garder en caisse. La France suit d'autres hypothèses.")


def afficher_plans(code_monde: str) -> int:
    """Every plan of plans/ under every school, in one world."""
    from modules.plans.hypotheses import ecoles
    from modules.plans.lecture import dette
    from modules.plans.plan import mondes, plans

    if code_monde not in mondes():
        print(f"Monde inconnu : {code_monde}. Au choix : {', '.join(mondes())}")
        return 2
    monde = mondes()[code_monde]
    print(f"Dette publique de la France en 2035, en % du PIB. {monde.nom}. {monde.description}".rstrip() + "\n")
    largeur = max(len(e.nom) for e in ecoles().values())
    lus = {nom: dette(p, monde=monde).par_ecole for nom, p in plans().items()}
    for i, p in enumerate(plans().values()):
        print(f"  {i + 1}. {p.nom}")
    print("\n" + " " * largeur + "".join(f"{i + 1:>7}" for i in range(len(lus))))
    for code, e in ecoles().items():
        print(f"{e.nom:{largeur}}" + "".join(f"{v[code]:7.0f}" for v in lus.values()))
    print("\nLes écoles sont à égalité : ni moyenne, ni classement.")
    return 0


def afficher_modeles() -> int:
    """The balance after a shock that costs 1 point of GDP: this engine beside the official models."""
    from modules.plans.lecture import comparer_aux_modeles

    print("Solde public hors intérêts après une mesure permanente qui coûte 1 point de PIB.")
    print("L'effet sur le PIB vient de l'étude ; seul le solde met le moteur à l'épreuve.")
    for c in comparer_aux_modeles():
        print(f"\n{c.nom}. {c.etude}. Écart maximal : {c.ecart:.2f} point")
        print("  Année    " + "".join(f"{a:7}" for a in c.annees))
        print("  Publié   " + "".join(f"{x:7.2f}" for x in c.publie))
        print("  Obtenu   " + "".join(f"{x:7.2f}" for x in c.obtenu))
    return 0


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    demande, options = sys.argv[1], sys.argv[2:]
    if demande == "monde":
        from modules.monde.commande import lancer_monde

        return lancer_monde(options)
    if demande == "liens":
        from modules.liens.commande import lancer_liens

        return lancer_liens(options)
    if demande == "etages":
        from modules.etages.commande import lancer_etages

        return lancer_etages(options)
    if demande == "biens_communs":
        from modules.biens_communs.commande import lancer_biens_communs

        return lancer_biens_communs(options)
    if demande == "circuit":
        from modules.circuit.commande import lancer_circuit

        return lancer_circuit(options)
    if demande == "cas-types":
        from modules.regles.cas_types import lancer_cas_types

        return lancer_cas_types(options)
    if demande == "agents":
        from modules.agents.exemple import lancer_agents

        return lancer_agents(options)
    if demande == "commune":
        from modules.commune.exemple import lancer_commune

        return lancer_commune(options)
    if demande == "continuite":
        from modules.continuite.exemple import lancer_continuite

        return lancer_continuite(options)
    if demande == "collectivites":
        from modules.collectivites.exemple import lancer_collectivites

        return lancer_collectivites(options)
    if demande == "dotations":
        from modules.dotations.commande import lancer_dotations

        return lancer_dotations(options)
    if demande == "association":
        from modules.association.exemple import lancer_association

        return lancer_association(options)
    if demande == "cooperative":
        from modules.cooperative.exemple import lancer_cooperative

        return lancer_cooperative(options)
    if demande == "institution":
        from modules.institution.exemple import lancer_institution

        return lancer_institution(options)
    if demande == "comptes":
        from modules.comptabilite.commande import lancer_comptes

        return lancer_comptes(options)
    if demande == "fiscalite":
        from modules.fiscalite.commande import lancer_fiscalite

        return lancer_fiscalite(options)
    if demande == "dsge":
        from modules.dsge.commande import lancer_dsge

        return lancer_dsge(options)
    if demande == "aide_commerce":
        from modules.aide_commerce.commande import lancer_aide_commerce

        return lancer_aide_commerce(options)
    if demande == "organisations":
        from modules.organisations.commande import lancer_organisations

        return lancer_organisations(options)
    if demande == "traites":
        from modules.traites.commande import lancer_traites

        return lancer_traites(options)
    if demande == "territoires":
        from modules.territoires.commande import lancer_territoires

        return lancer_territoires(options)
    if demande == "prospective":
        from modules.prospective.commande import lancer_prospective

        return lancer_prospective(options)
    if demande == "equilibre":
        from modules.equilibre.commande import lancer_equilibre

        return lancer_equilibre(options)
    if demande == "faillites":
        from modules.faillites.commande import lancer_faillites

        return lancer_faillites(options)
    if demande == "generations":
        from modules.generations.commande import lancer_generations

        return lancer_generations(options)
    if demande == "droit":
        from modules.demarches.commande import lancer_droit

        return lancer_droit(options)
    if demande == "urbanisme":
        from modules.urbanisme.commande import lancer_urbanisme

        return lancer_urbanisme(options)
    if demande == "services":
        from modules.services_publics.commande import lancer_services

        return lancer_services(options)
    if demande == "cout":
        from modules.foyers.cout import lancer_cout

        return lancer_cout(options)
    if demande == "pauvrete":
        from modules.foyers.pauvrete import lancer_pauvrete

        return lancer_pauvrete(options)
    if demande == "reforme":
        from modules.reformes.commande import lancer_reforme

        return lancer_reforme(options)
    if demande == "menages":
        from modules.menages.commande import lancer_menages

        return lancer_menages(options)
    if demande == "branches":
        from modules.branches.commande import lancer_branches

        return lancer_branches(options)
    if demande == "regles":
        from modules.regles.commande import lancer_regles

        return lancer_regles(options)
    if demande == "evaluation":
        from modules.evaluation.commande import lancer_evaluation

        return lancer_evaluation(options)
    if demande == "transparence":
        from modules.transparence.commande import lancer_transparence

        return lancer_transparence(options)
    if demande == "regalien":
        from modules.regalien.commande import lancer_regalien

        return lancer_regalien(options)
    if demande == "etat":
        from modules.etat.commande import lancer_etat

        return lancer_etat(options)
    if demande == "achats":
        from modules.achats.commande import lancer_achats

        return lancer_achats(options)
    if demande == "assistant":
        from modules.assistants.commande import lancer_assistant

        return lancer_assistant(options)
    if demande == "plans" and len(options) <= 1:
        return afficher_plans(*(options or ["calme"]))
    if demande == "attentes" and options in ([], ["figer"]):
        from modules.attentes import budget, messages

        if options:
            chemin = budget.figer_suivant()
            print(f"Figé : {chemin.name}" if chemin else "Rien à figer : c'est déjà fait, ou le dernier détail manque.")
            return 0
        print("\n".join(messages().values()))
        return 0
    if demande in ("recul", "ecarts"):
        if options:
            print(__doc__)
            return 2
        afficher_recul() if demande == "recul" else afficher_ecarts()
        return 0
    if demande == "carte" and not options:
        from ecran.carte import construire as construire_carte

        print(construire_carte())
        return 0
    if demande == "modeles" and not options:
        return afficher_modeles()
    codes = [o for o in options if o in PAYS]
    fichiers = [o for o in options if o not in PAYS]
    seul = demande in ("controles", "ecran", "atlas")
    if len(codes) > 1 or len(fichiers) > 1 or (seul and fichiers) or (demande in ("pays", "ecran", "atlas") and codes):
        print(__doc__)
        return 2
    if demande == "ecran":
        from ecran.construire import construire, construire_plans, construire_simulateur

        print(construire())
        print(construire_plans())
        print(construire_simulateur())
        return 0
    if demande == "atlas":
        from ecran.atlas import construire as construire_atlas

        print(construire_atlas())
        return 0
    parametres = lire_parametres(Path(fichiers[0]), PAYS) if fichiers else ORIGINE
    pays = codes[0] if codes else "fr"
    if demande == "pays":
        afficher_parametres(parametres)
        afficher_pays(parametres)
        return 0
    controles = controler(pays)
    if demande == "controles":
        afficher_controles(controles)
        print(f"\n{bilan(controles).capitalize()}", end="")
    else:
        if fichiers:
            afficher_parametres(parametres)
        afficher_scenario(Path(demande), pays, parametres)
    print(f"\n{mention(controles)}" + (", jugée sur ses réglages d'origine" if fichiers else ""))
    return 1 if any(c.etat == "echec" for c in controles) else 0


if __name__ == "__main__":
    sys.exit(main())
