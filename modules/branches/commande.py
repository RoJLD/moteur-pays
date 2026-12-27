"""`python lancer.py branches`: the 38 branches of a country, one of them, a scenario, or the checks.

python lancer.py branches                                         # the 38 branches, France
python lancer.py branches us                                      # another country (fr, de, it, us)
python lancer.py branches CL                                      # one branch: its suppliers, its customers
python lancer.py branches scenarios/branches/plan-construction.toml
python lancer.py branches importations                            # what each use contains, home and foreign
python lancer.py branches carbone                                 # emissions of each branch, and of each use
python lancer.py branches controles us
"""

from pathlib import Path

from modules.branches.controles import controler
from modules.branches.modele import Modele
from modules.branches.nombres import nombre, pourcent
from modules.branches.prix import Carbone, Repercussions, repercuter
from modules.branches.scenarios import Scenario, lire_scenario
from packs.ocde_branches import GAZ, MENAGES, annee_des_emissions, charger, emissions, fiche_pays, pays_couverts
from socle.branches import BRANCHES, USAGES


def _premiers(parts: dict[str, float], combien: int = 6) -> list[tuple[str, float]]:
    return sorted(((b, v) for b, v in parts.items() if v > 0), key=lambda x: -x[1])[:combien]


def afficher_pays(m: Modele, p: dict) -> None:
    t = m.t
    print(f"{p['nom']}, {t.annee} : les 38 branches\n")
    print("Entraîne : production mise en route dans tout le pays pour 1 de demande, elle comprise")
    print("Importé : ce que la branche et ses fournisseurs achètent à l'étranger, pour 1 de demande")
    print("Export : part de l'activité qui dépend des exportations, directement ou par ses clients\n")
    print(f"{'':50}{'Part du PIB':>12}{'Entraîne':>10}{'Importé':>9}{'Export':>8}")
    total = t.valeur_ajoutee
    for b, c in sorted(t.comptes.items(), key=lambda x: -x[1].valeur_ajoutee):
        if not c.production:
            continue
        entraine = sum(m.besoins[i][b] for i in BRANCHES)
        importe = m.effet({b: 1.0}).importations
        ligne = f"{b} {BRANCHES[b]:47}{pourcent(c.valeur_ajoutee / total, 1):>12}{nombre(entraine, 2):>10}{pourcent(importe):>9}"
        print(f"{ligne}{pourcent(m.debouches(b)['exportations']):>8}")


def afficher_branche(m: Modele, p: dict, branche: str) -> None:
    c = m.t.comptes[branche]
    print(f"{p['nom']}, {m.t.annee} : {BRANCHES[branche]}\n")
    if not c.production:
        print("Cette branche ne produit rien ici")
        return
    print(
        f"Production : {nombre(c.production / 1e3)} Md{p['monnaie']}, dont valeur ajoutée {pourcent(c.valeur_ajoutee / c.production)}"
    )
    print("\nSes fournisseurs dans le pays, toute la chaîne, pour 100 de production")
    for b, v in _premiers(m.fournisseurs(branche)):
        print(f"  {nombre(100 * v, 1):>6}  {BRANCHES[b]}")
    print("\nCe qu'elle importe directement, pour 100 de production")
    for b, v in _premiers({b: m.t.achats_importes[b][branche] / c.production for b in BRANCHES}):
        print(f"  {nombre(100 * v, 1):>6}  {BRANCHES[b]}")
    print("\nDans quoi finit sa production")
    for b, v in _premiers(m.clients(branche)):
        print(f"  {pourcent(v):>6}  {BRANCHES[b]}")
    print("\nDe quelle dépense elle vit")
    for u, v in _premiers(m.debouches(branche)):
        print(f"  {pourcent(v):>6}  {USAGES[u]}")


def afficher_demande(m: Modele, demande: dict[str, float], monnaie: str) -> None:
    e, total = m.effet(demande), sum(demande.values())
    va, salaires = sum(e.valeur_ajoutee.values()), sum(e.salaires.values())

    def ligne(nom: str, v: float) -> None:
        print(f"  {nom:44}{nombre(v):>10} M{monnaie}{pourcent(v / total):>8}")

    print(f"Pour {nombre(total)} M{monnaie} de demande")
    ligne("Revenus créés dans le pays", va)
    ligne("  dont salaires et cotisations", salaires)
    ligne("Achats à l'étranger", e.importations)
    ligne("Taxes sur les achats, subventions déduites", e.taxes)
    print("\nOù naissent ces revenus")
    for b, v in sorted(e.valeur_ajoutee.items(), key=lambda x: -abs(x[1]))[:8]:
        ligne(BRANCHES[b], v)
    print("\nRecettes fixes, aucune pénurie, revenus non redépensés : c'est ce que la demande met en route, pas son effet final")


def afficher_importations(m: Modele, p: dict) -> None:
    print(f"{p['nom']}, {m.t.annee} : de quoi est faite chaque dépense\n")
    print(f"{'':36}{'Montant':>12}{'Gagné ici':>11}{'Importé tel quel':>18}{'Importé par les branches':>26}{'Taxes':>7}")
    for u, nom in USAGES.items():
        c, direct = m.contenu(u), sum(m.t.demande_importee[u].values())
        parts = [pourcent(x / c.total) for x in (c.valeur_ajoutee, direct, c.importations - direct, c.taxes)]
        print(f"{nom:36}{nombre(c.total / 1e3):>8} Md{p['monnaie']}{parts[0]:>11}{parts[1]:>18}{parts[2]:>26}{parts[3]:>7}")


def afficher_carbone(c: Carbone, p: dict) -> None:
    gaz = next(iter(g for g in GAZ if g in c.emissions))
    emis, propre, chaine, usages = c.de(gaz), c.par_unite(gaz), c.chaine(gaz), c.par_usage(gaz)
    print(f"{p['nom']}, {c.m.t.annee} : émissions, {GAZ[gaz]}\n")
    print("Chaîne : grammes émis dans le pays, fournisseurs compris, pour 1 de vente. Ce qui est émis à l'étranger n'y est pas\n")
    print(f"{'':50}{'Mt':>7}{'g par ' + p['monnaie'] + ' produit':>18}{'Chaîne':>9}")
    for b in sorted(BRANCHES, key=lambda b: -emis[b]):
        if emis[b] and c.m.t.comptes[b].production:
            print(f"{b} {BRANCHES[b]:47}{nombre(emis[b] / 1e6, 1):>7}{nombre(propre[b]):>18}{nombre(chaine[b]):>9}")
    print(f"{'   Ménages, voiture et chauffage':50}{nombre(emis[MENAGES] / 1e6, 1):>7}")
    print("\nPour qui les branches émettent, en Mt")
    for u, v in usages.items():
        print(f"  {USAGES[u]:36}{nombre(v / 1e6, 1):>7}")


def afficher_prix(m: Modele, r: Repercussions, s: Scenario, monnaie: str) -> None:
    def ligne(nom: str, v: float, sur: float | None = None) -> None:
        if abs(v) >= 0.5:
            print(f"  {nom:44}{nombre(v):>10} M{monnaie}" + (f"{pourcent(v / sur, 2):>9} de leur dépense" if sur else ""))

    print("Ce que ça coûte la première année, si personne ne change ses achats")
    ligne("Importations plus chères", r.facture)
    ligne("Taxe payée par les branches", r.charges)
    ligne("Taxe payée directement par les ménages", r.menages_direct)
    ligne("TVA en plus", r.tva)
    print("\nQui paie à la fin")
    payes = m.t.demande_prix_payes
    ligne("Ménages", r.menages, payes["menages"])
    ligne("  par leurs achats, hors TVA", r.usages["menages"])
    ligne("Administrations", r.usages["administrations"], payes["administrations"])
    ligne("Investissement", r.usages["investissement"], payes["investissement"])
    ligne("Clients étrangers", r.usages["exportations"], payes["exportations"])
    ligne("Transport des importations, biens d'occasion", r.autres_ventes)
    ligne("Entreprises, sur leurs marges", -sum(v for v in r.marges.values() if v < 0))
    ligne("Entreprises qui y gagnent", sum(v for v in r.marges.values() if v > 0))
    print("\nPrix qui montent le plus")
    for b, v in _premiers({b: v for b, v in r.prix.items() if m.t.comptes[b].production}, 8):
        print(f"  {BRANCHES[b]:44}{pourcent(v, 1):>8}")
    transmis = pourcent(s.reglages.repercussion)
    print(
        f"\nHausse de coûts transmise aux clients : {transmis}. Quantités et salaires fixes : c'est la facture avant toute réaction"
    )


def essayer(m: Modele, s: Scenario, code: str, monnaie: str) -> None:
    if s.demande:
        print()
        afficher_demande(m, s.demande, monnaie)
    if s.prix_importations:
        print(
            "\nImportations plus chères : " + ", ".join(f"{BRANCHES[b]} {pourcent(v, 1)}" for b, v in s.prix_importations.items())
        )
        afficher_prix(m, repercuter(m, s.prix_importations, reglages=s.reglages), s, monnaie)
    if t := s.taxe_carbone:
        print(f"\nTaxe de {nombre(t.prix)} {monnaie} par tonne, {GAZ[t.gaz]}")
        afficher_prix(m, Carbone(m, emissions(code, m.t.annee)).taxer(t, s.reglages), s, monnaie)


def lancer_branches(options: list[str]) -> int:
    pays = [o for o in options if o in pays_couverts()]
    branches = [o for o in options if o in BRANCHES]
    fichiers = [o for o in options if o.endswith(".toml")]
    vues = [o for o in options if o in ("controles", "importations", "carbone")]
    demandes = len(branches) + len(fichiers) + len(vues)
    if len(pays) + demandes != len(options) or len(pays) > 1 or demandes > 1:
        print(__doc__)
        return 2
    scenario = lire_scenario(Path(fichiers[0])) if fichiers else None
    code = pays[0] if pays else scenario.pack if scenario else "fr"
    controles = controler(code)
    if vues == ["controles"]:
        from lancer import afficher_controles

        afficher_controles(controles)
    else:
        annee = scenario.annee if scenario and code == scenario.pack else None
        if vues == ["carbone"] or (scenario and scenario.taxe_carbone):
            annee = annee or annee_des_emissions(code)
        p, m = fiche_pays(code), Modele(charger(code, annee))
        if branches:
            afficher_branche(m, p, branches[0])
        elif scenario:
            print(f"{p['nom']}, {m.t.annee} : {scenario.nom}")
            ici = f"Hypothèse écrite avant l'essai : {scenario.hypothese}"
            print(ici if code == scenario.pack else "Scénario écrit pour un autre pays, appliqué ici pour comparer")
            essayer(m, scenario, code, p["monnaie"])
        elif vues == ["importations"]:
            afficher_importations(m, p)
        elif vues == ["carbone"]:
            afficher_carbone(Carbone(m, emissions(code, m.t.annee)), p)
        else:
            afficher_pays(m, p)
    print(f"\nContrôles des branches réussis : {sum(c.etat == 'ok' for c in controles)} sur {len(controles)}")
    return 1 if any(c.etat == "echec" for c in controles) else 0
