"""`python lancer.py aide_commerce`: development aid, and what bans, tariffs and agreements change.

python lancer.py aide_commerce                                    # French aid: how much, to whom, what for, the 0.7 % promise
python lancer.py aide_commerce de annee=2019                      # another donor (fr, de, it, us, jp, kr), another year
python lancer.py aide_commerce cible=0.55                         # another target, in % of national income
python lancer.py aide_commerce partenaire=RUS                     # what is sold to, and bought from, one country
python lancer.py aide_commerce scenarios/commerce/mercosur.toml   # a written measure, then its limits
python lancer.py aide_commerce embargo=RUS                        # stop everything with a country, or several: RUS+KAZ
python lancer.py aide_commerce droits=USA:15 riposte=20           # its tariffs on us, ours on its goods, in %
python lancer.py aide_commerce episodes                           # Russia, Brexit, Canada, Japan, United States: what trade did
python lancer.py aide_commerce controles
"""

from pathlib import Path

from modules.aide_commerce.aide import annees, bilan, par_secteur, part_liee, premiers_receveurs
from modules.aide_commerce.controles import controler
from modules.aide_commerce.episodes import EUROPEENS, constater, episodes
from modules.aide_commerce.mesures import Mesure, achats, lire_mesure, nommer, suites, variantes, ventes
from modules.branches.nombres import nombre, pourcent
from packs.aide_commerce.donnees import (
    BIENS,
    DECLARANTS,
    DEPENSES,
    DONATEURS,
    MONDE,
    PARTENAIRES,
    SECTEURS,
    annees_par_produit,
    noms,
    par_branche,
    vendu,
)
from packs.ocde_branches import pays_couverts
from socle.branches import BRANCHES

MONNAIES = {"fr": "€", "de": "€", "it": "€", "us": "$", "jp": "¥", "kr": "₩"}
PROMESSE = 0.7
MONTREES = 5
NATURES = {
    "source": "Les données, contre elles-mêmes",
    "calcul": "Le calcul, contre des études publiées",
    "fait": "Les textes, contre ce que les ventes ont fait ensuite, comparées aux ventes ailleurs",
}


def _signe(x: float, decimales: int = 1) -> str:
    texte = nombre(x, decimales)
    return texte if texte.startswith("−") or round(x, decimales) == 0 else f"+{texte}"


def _nom(pays: str) -> str:
    return noms()[DECLARANTS[pays]]


def afficher_aide(pays: str, annee: int | None, cible: float) -> None:
    b, m = bilan(pays, annee), MONNAIES[pays]
    print(f"{_nom(pays)}, {b.annee} : aide publique au développement\n")
    print(f"Total : {nombre(b.total / 1e3, 1)} Md{m}, soit {nombre(b.part_revenu, 2)} % du revenu national\n")
    for c, v in sorted(b.depenses.items(), key=lambda x: list(DEPENSES).index(x[0])):
        print(f"  {DEPENSES[c]:46}{nombre(v / 1e3, 1):>10} Md{m}{pourcent(v / b.total):>8}")
    print(f"\nDépensé dans le pays même (réfugiés, études, administration) : {pourcent(b.sur_place)}")
    liee, part = part_liee(pays)
    print(f"À dépenser auprès des entreprises du donateur, en tout ou partie : {pourcent(part)} de l'aide directe, {liee}")
    manque = b.manque(cible)
    print(
        f"Pour atteindre {nombre(cible, 2)} % du revenu national, {'il manquait' if manque > 0 else 'il y avait de trop'} ",
        end="",
    )
    print(f"{nombre(abs(manque) / 1e3, 1)} Md{m} en {b.annee}")
    if b.annee >= 2019:
        print(f"\n{'Premiers pays aidés, versements nets':38}{'Aide, M$':>10}{'Part':>7}{'Ce qui leur est vendu, M$':>28}")
        for r in premiers_receveurs(pays, b.annee):
            print(f"  {r.nom[:35]:36}{nombre(r.aide):>10}{pourcent(r.part):>7}{nombre(r.ventes):>28}")
        print("Part : de l'aide directe donnée à un pays précis")
        try:
            secteurs = par_secteur(pays, b.annee)
        except KeyError:
            secteurs = {}
        if secteurs:
            print("\nÀ quoi elle sert, en part des engagements d'aide directe")
            for c, v in sorted(secteurs.items(), key=lambda x: -x[1]):
                print(f"  {SECTEURS[c]:46}{pourcent(v):>8}")
    print(f"\nAnnées connues : {annees(pays)[0]} à {annees(pays)[-1]}. Source : OCDE. Jusqu'en 2017, versements nets")


def afficher_partenaire(pays: str, partenaire: str, annee: int) -> None:
    nous = DECLARANTS[pays]
    v, a = par_branche(nous, partenaire, annee), par_branche(partenaire, nous, annee)
    tv, ta = par_branche(nous, MONDE, annee), par_branche(MONDE, nous, annee)
    print(f"{_nom(pays)} et {nommer([partenaire])}, biens échangés en {annee}, en millions de dollars\n")
    print(f"{'':44}{'Vendus':>10}{'Part de nos ventes':>21}{'Achetés':>10}{'Part de nos achats':>21}")
    for b in sorted(BIENS, key=lambda b: -(v[b] + a[b])):
        parts = [pourcent(x[b] / t[b], 1) if t[b] else "" for x, t in ((v, tv), (a, ta))]
        print(f"{BRANCHES[b]:44}{nombre(v[b]):>10}{parts[0]:>21}{nombre(a[b]):>10}{parts[1]:>21}")
    totaux = [
        (vendu(*c, annee), vendu(*t, annee))
        for c, t in (((nous, partenaire), (nous, MONDE)), ((partenaire, nous), (MONDE, nous)))
    ]
    parts = [pourcent(x / t, 1) for x, t in totaux]
    print(f"{'Tous les biens':44}{nombre(totaux[0][0]):>10}{parts[0]:>21}{nombre(totaux[1][0]):>10}{parts[1]:>21}")
    print("\nLes services n'y sont pas. Source : OCDE, échanges équilibrés entre ce que chacun déclare")


def afficher_mesure(m: Mesure) -> None:
    v, a = ventes(m), achats(m)
    print(f"{m.nom}\nHypothèse écrite avant l'essai : {m.hypothese}\n")
    print(f"{_nom(m.pays)} et {nommer(m.partenaires)}, biens échangés en {m.annee_commerce}")
    vendus, achetes = sum(v.avant.values()), sum(a.part[b] * a.monde[b] for b in a.part)
    print(f"  Vendus : {nombre(vendus / 1e3, 1)} Md$, {pourcent(vendus / sum(v.monde.values()), 1)} de nos ventes de biens")
    print(f"  Achetés : {nombre(achetes / 1e3, 1)} Md$, {pourcent(achetes / sum(a.monde.values()), 1)} de nos achats de biens\n")
    cas = {"basse": variantes(m)["basse"], "centrale": m, "haute": variantes(m)["haute"]}
    print(f"{'Le commerce réagit':52}{'peu':>10}{'au centre':>12}{'beaucoup':>10}")

    def ligne(nom: str, valeurs: list[str]) -> None:
        print(f"{nom:52}{valeurs[0]:>10}{valeurs[1]:>12}{valeurs[2]:>10}")

    ligne("Ventes à ces pays, %", [_signe(100 * ventes(x).variation) for x in cas.values()])
    ligne("Payé en plus à l'étranger pour les mêmes biens, Md$", [_signe(achats(x).surcout / 1e3) for x in cas.values()])
    if m.pays not in pays_couverts():
        print(f"\nLes branches de ce pays ne sont pas encore décrites : la suite n'existe que pour {', '.join(pays_couverts())}")
        return
    lus = [suites(x) for x in cas.values()]
    ligne("Revenus perdus avec ces ventes, % du total", [_signe(100 * s.activite, 2) for s in lus])
    print(f"\nUne fois les prix ajustés, départ {lus[1].annee}")
    for nom, moment in (("tout de suite", "tout_de_suite"), ("travail et machines déplacés", "ensuite")):
        for champ, titre in (("pib", "PIB en volume"), ("consommation", "Consommation des ménages")):
            ligne(f"  {titre}, {nom}, %", [_signe(100 * (getattr(getattr(s, moment), champ) - 1), 2) for s in lus])
    if any(abs(s.ensuite.recettes) > 1 for s in lus):
        monnaie = MONNAIES[m.pays]
        ligne(f"  Droits de douane reçus, Md{monnaie}", [_signe(s.ensuite.recettes / 1e3) for s in lus])
    rang = sorted(((x, b) for b, x in lus[1].par_branche.items() if abs(x) > 1e-4), key=lambda x: -abs(x[0]))
    if rang:
        print("\nBranches les plus touchées par les ventes perdues ou gagnées, fournisseurs compris, % de leurs revenus")
        for x, b in rang[:MONTREES]:
            print(f"  {BRANCHES[b]:50}{_signe(100 * x):>10}")
    plus_chers = sorted(((x, b) for b, x in a.prix.items() if abs(x) > 1e-3), key=lambda x: -abs(x[0]))
    if plus_chers:
        print("\nImportations dont le prix payé bouge le plus, %")
        for x, b in plus_chers[:MONTREES]:
            print(f"  {BRANCHES[b]:50}{_signe(100 * x):>10}")
    print(
        "\nBiens seulement. Ni pénurie, ni hausse mondiale des prix, ni chômage durable : chaque emploi perdu se retrouve ailleurs"
    )
    print("Les pays tiers ne réagissent pas, et rien ne passe par un voisin")


def afficher_episodes() -> None:
    print("Ce que les échanges de biens ont fait. D'autres causes jouent aussi : c'est un constat, pas un effet mesuré\n")
    for e in episodes().values():
        print(f"{e.nom}, {e.date:%d/%m/%Y} : {e.avant} à {e.apres}, {e.attendu} attendue")
        print(
            f"  {'':12}{'Ventes, %':>11}{'Ailleurs, %':>13}{'Écart, %':>10}{'Achats, %':>12}{'Ailleurs, %':>13}{'Écart, %':>10}"
        )
        for pays in EUROPEENS:
            c = constater(e, pays)
            chiffres = (c.ventes, c.ventes_ailleurs, c.ecart, c.achats, c.achats_ailleurs, c.ecart_achats)
            textes = [_signe(100 * x, 0) for x in chiffres]
            print(f"  {_nom(pays):12}" + "".join(f"{x:>{k}}" for x, k in zip(textes, (11, 13, 10, 12, 13, 10), strict=True)))
            if e.detours:
                print(f"  {'':12}Ventes perdues : {nombre(-c.perdu / 1e3, 1)} Md$. En plus chez les voisins : ", end="")
                print(f"{nombre(c.detours / 1e3, 1)} Md$")
        if e.detours:
            print(f"  Voisins : {nommer(e.detours)}. Leur propre croissance y est aussi")
        print()


def afficher_controles() -> None:
    nature = ""
    tous = controler()
    for c in tous:
        if c.nature != nature:
            nature = c.nature
            print(f"\n{NATURES[nature]}\n{'':74}{'Attendu':>17}{'Obtenu':>10}")
        print(f"  {c.nom:72}{c.attendu:>17}{nombre(c.obtenu, 2):>10}{'' if c.tenu else '  non retrouvé'}")
        if c.nature == "calcul":
            print(f"    {c.source}")
    print()
    for n, nom in (("source", "données"), ("calcul", "études"), ("fait", "faits")):
        lus = [c for c in tous if c.nature == n]
        print(f"{nom.capitalize()} : {sum(c.tenu for c in lus)} retrouvés sur {len(lus)}")


def _codes(texte: str) -> tuple[str, ...]:
    codes = tuple(texte.upper().split("+"))
    if inconnus := set(codes) - set(PARTENAIRES):
        raise ValueError(f"unknown partners: {', '.join(sorted(inconnus))}, choose among {', '.join(PARTENAIRES)}")
    return codes


def _mesure(pays: str, cles: dict[str, str], annee: int | None) -> Mesure:
    """A measure typed on the command line: every good alike."""
    annee = annee or annees_par_produit()[-1]
    if "embargo" in cles:
        partenaires = _codes(cles["embargo"])
        coupe = dict.fromkeys(BIENS, 1.0)
        nom = f"Arrêt de tous les échanges de biens : {nommer(partenaires)}"
        return Mesure(nom, "aucune", pays, partenaires, annee, ventes_interdites=coupe, achats_interdits=coupe)
    codes, _, taux = cles["droits"].partition(":")
    partenaires, riposte = _codes(codes), float(cles.get("riposte", 0)) / 100
    nom = f"{nommer(partenaires)} : {taux} % de droits sur nos biens, {nombre(100 * riposte)} % sur les leurs"
    eux, nous = (dict.fromkeys(BIENS, (0.0, x)) for x in (float(taux) / 100, riposte))
    return Mesure(nom, "aucune", pays, partenaires, annee, droits_chez_eux=eux, droits_chez_nous=nous)


def lancer_aide_commerce(options: list[str]) -> int:
    pays, mode, fichier, cles = "fr", "", None, {}
    connues = {"annee", "cible", "partenaire", "embargo", "droits", "riposte"}
    try:
        for o in options:
            cle, egal, valeur = o.partition("=")
            if egal and cle in connues:
                cles[cle] = valeur
            elif o in ("episodes", "controles"):
                mode = o
            elif o in DECLARANTS:
                pays = o
            elif o.endswith(".toml") and Path(o).exists():
                fichier = Path(o)
            else:
                raise ValueError(f"unknown option « {o} »")
        annee = int(cles["annee"]) if "annee" in cles else None
        if "riposte" in cles and "droits" not in cles:
            raise ValueError("`riposte` answers `droits`")
        if mode:
            {"episodes": afficher_episodes, "controles": afficher_controles}[mode]()
        elif fichier:
            afficher_mesure(lire_mesure(fichier))
        elif "embargo" in cles or "droits" in cles:
            afficher_mesure(_mesure(pays, cles, annee))
        elif "partenaire" in cles:
            (partenaire,) = _codes(cles["partenaire"])
            afficher_partenaire(pays, partenaire, annee or annees_par_produit()[-1])
        elif pays not in DONATEURS:
            raise ValueError(f"{pays}: no aid described, only for {', '.join(DONATEURS)}")
        else:
            afficher_aide(pays, annee, float(cles.get("cible", PROMESSE)))
    except ValueError as e:
        print(f"{e}\n\n{__doc__}")
        return 1
    return 0
