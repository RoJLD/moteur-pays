"""`python lancer.py faillites`: which shock makes firms fail, and how far failures travel from one firm and one bank to the next.

python lancer.py faillites                                    # an ordinary year, then five shocks side by side
python lancer.py faillites demande=-3                         # final demand 3 % lower, for good
python lancer.py faillites demande:construction=-10           # in one sector: who else falls
python lancer.py faillites taux=2 banques=1                   # dearer loans, banks that lose a point of own funds
python lancer.py faillites monde=recession                    # one of hypotheses/mondes, from the year it hits
python lancer.py faillites reforme=reformes/tva-contre-prime.toml  # activity, wages, prices and levies on firms
python lancer.py faillites demande=-3 decouvert=30            # another choice for this run
python lancer.py faillites sensibilites                       # which choices matter most
python lancer.py faillites choix
python lancer.py faillites controles
"""

from pathlib import Path

from modules.branches.nombres import nombre
from modules.circuit.economie import lire_economie
from modules.circuit.modele import Economie, Etat
from modules.faillites.lecture import ANNEES, controles, effets, jouer, moyenne, par_secteur, sensibilites
from modules.faillites.modele import SANS_CHOC, Choc, Choix, lire_choix, lire_fiche, lire_reactions

EXEMPLES = (
    ("Demande plus basse de 1 %", Choc({"tous": (-1.0,)})),
    ("Demande plus basse de 3 %", Choc({"tous": (-3.0,)})),
    ("Construction : demande plus basse de 10 %", Choc({"construction": (-10.0,)})),
    ("Prêts plus chers de 2 points", Choc(taux=2.0)),
    ("Banques : un point de fonds propres perdu", Choc(banques=1.0)),
)
PAR_LES_ENTREPRISES = ("cotisations_employeurs", "impot_societes")
RECESSION = Choc({"tous": (-3.0,)})


def _signe(x: float, decimales: int = 1) -> str:
    texte = nombre(x, decimales)
    return texte if texte.startswith("−") or round(x, decimales) == 0 else f"+{texte}"


def comparer(pays: str, c: Choix) -> None:
    a = moyenne(jouer(pays, c, SANS_CHOC))[0]
    print("Une année ordinaire, huit secteurs, micro-entrepreneurs exclus")
    print(f"  {nombre(a.defaillances)} défaillances, {nombre(a.emplois)} milliers d'emplois dans ces entreprises")
    print(f"  {nombre(a.impayes, 1)} Md€ de factures jamais payées à leurs fournisseurs\n")
    print("Défaillances en plus, en % d'une année ordinaire\n")
    print(f"{'':48}{'an 1':>8}{'an 2':>8}{'an 3':>8}   dont chaînes, an 1")
    for nom, choc in EXEMPLES:
        e = effets(pays, c, choc)
        print(f"{nom:48}" + "".join(f"{_signe(x.defaillances):>8}" for x in e) + f"{_signe(e[0].chaines):>14}")
    print("\nChaînes : factures impayées et commandes perdues, qui font tomber des entreprises que le choc seul aurait épargnées")
    print("Chaque chiffre est la moyenne de huit tirages : un écart de deux ou trois points peut venir du hasard")


def detailler(pays: str, c: Choix, choc: Choc, titre: str) -> None:
    print(titre + "\n")
    print(f"{'':8}{'Défaillances':>14}{'entre':>18}{'dont chaînes':>14}{'Emplois touchés':>17}{'Ventes':>9}{'Banques':>9}")
    for i, x in enumerate(effets(pays, c, choc), 1):
        bornes = f"{_signe(x.bornes[0], 0)} et {_signe(x.bornes[1], 0)} %"
        print(
            f"{f'An {i}':8}{_signe(x.defaillances) + ' %':>14}{bornes:>18}{_signe(x.chaines):>14}"
            f"{_signe(x.emplois) + ' %':>17}{_signe(x.activite):>9}{_signe(x.solidite, 2):>9}"
        )
    print("\nEntre : le plus bas et le plus haut de huit tirages. Ventes en %, fonds propres des banques en points\n")
    print(f"{'Première année, par secteur':32}{'Sans':>9}{'Avec':>9}{'Écart':>9}")
    for k, (sans, avec) in par_secteur(pays, c, choc).items():
        nom = lire_fiche(pays)["secteurs"][k]["nom"]
        print(f"{nom:32}{nombre(sans):>9}{nombre(avec):>9}{_signe(100 * (avec / sans - 1)) + ' %':>9}")


def afficher_controles(pays: str) -> None:
    tous = controles(pays)
    print(f"{'':76}{'Publié':>9}{'Obtenu':>9}")
    for x in tous:
        d = 0 if x.publie > 1000 else 2 if x.publie < 1 else 1
        marque = " (a servi au calage)" if x.cale else ""
        print(
            f"{x.nom:76}{nombre(x.publie, d):>9}{nombre(x.obtenu, d):>9}  {x.unite}{marque}{'' if x.tenu else '  hors tolérance'}"
        )
    libres = [x for x in tous if not x.cale]
    print(
        f"\n{sum(x.tenu for x in libres)} résultats publiés sur {len(libres)} retrouvés, sans compter ceux qui ont servi au calage"
    )
    print("Sources : " + " ; ".join(dict.fromkeys(x.source for x in tous)))


def _trimestres(annuelles: list[float]) -> tuple[float, ...]:
    return tuple(x for x in annuelles for _ in range(4))


def _monde(code: str) -> tuple[Choc, str]:
    from modules.plans.plan import mondes

    if code not in mondes():
        raise ValueError(f"unknown world « {code} », choose among {', '.join(mondes())}")
    m = mondes()[code]
    activite, taux = (m.series.get(k, {}) for k in ("activite_an", "taux_an"))
    debut = min([a for s in (activite, taux) for a, x in s.items() if x], default=None)
    if debut is None:
        raise ValueError(f"« {code} » changes neither activity nor interest rates")
    demande = [100 * activite.get(debut + i, 0.0) for i in range(ANNEES)]
    hausse = 100 * max(taux.values(), default=0.0)
    return Choc({"tous": _trimestres(demande)}, taux=hausse), f"{m.nom}, à partir de {debut}. {m.description}"


def _entreprises(mesures: dict[str, float], e: Etat, eco: Economie) -> tuple[float, float, float]:
    """(cost of work, selling price, corporate tax) for firms, in %. Wages and prices are the circuit's: they give back part of a cut."""
    travail = e.salaires - mesures.get("cotisations_employeurs", 0.0) / eco.remunerations
    return travail, e.prix, -mesures.get("impot_societes", 0.0) / eco.impot_societes


def _reforme(chemin: str) -> tuple[Choc, str]:
    from modules.reformes.reforme import activite, chiffree, lire_reforme

    r = chiffree(lire_reforme(Path(chemin)))[0]
    eco = lire_economie(r.plan.pays)
    annees, etats = activite(r)
    mesures = [{m: sum(p.montant for p in r.montants(a) if p.mesure == m) for m in PAR_LES_ENTREPRISES} for a in annees]
    lues = [(e.pib, *_entreprises(m, e, eco)) for m, e in zip(mesures, etats, strict=True)]
    debut = next((i for i, x in enumerate(lues) if any(abs(y) > 1e-9 for y in x)), 0)
    pib, travail, prix, impot = (list(x) for x in zip(*lues[debut : debut + ANNEES], strict=True))

    def dire(serie: list[float]) -> str:
        return ", ".join(f"{_signe(x, 2)} % en {annees[debut + i]}" for i, x in enumerate(serie))

    noms = {"Activité": pib, "Coût du travail": travail, "Prix de vente": prix, "Impôt sur les sociétés": impot}
    lignes = [f"{nom} : {dire(x)}" for nom, x in noms.items() if any(abs(y) >= 0.005 for y in x)]
    titre = f"{r.plan.nom}\nLu dans le circuit et appliqué à chaque entreprise\n" + "\n".join(f"  {x}" for x in lignes)
    series = (_trimestres(x) for x in (travail, prix, impot))
    return Choc({"tous": _trimestres(pib)}, **dict(zip(("travail", "prix", "impot"), series, strict=True))), titre


def lire_options(pays: str, options: list[str]) -> tuple[str, Choc, dict[str, float], str]:
    """(what to show, shock, changed choices, title)."""
    mode, changes, demande, simples, fichiers = "", {}, {}, {}, []
    for o in options:
        cle, egal, valeur = o.partition("=")
        nom, _, secteur = cle.partition(":")
        if not egal and cle in {"sensibilites", "choix", "controles"} and not mode:
            mode = cle
        elif nom == "demande" and egal:
            if secteur and secteur not in lire_fiche(pays)["secteurs"]:
                raise ValueError(f"unknown sector « {secteur} », choose among {', '.join(lire_fiche(pays)['secteurs'])}")
            demande[secteur or "tous"] = (float(valeur),)
        elif cle in ("taux", "banques") and egal:
            simples[cle] = float(valeur)
        elif cle in ("monde", "reforme") and egal:
            fichiers.append((cle, valeur))
        elif cle in lire_reactions() and egal:
            changes[cle] = float(valeur)
        else:
            raise ValueError(f"« {o} » is neither a shock (demande, taux, banques, monde, reforme) nor a choice with its value")
    if fichiers and (demande or simples or len(fichiers) > 1):
        raise ValueError("a world or a reform is read alone")
    if mode and (fichiers or demande or simples):
        raise ValueError(f"shocks are not read with `{mode}`")
    if fichiers:
        choc, titre = (_monde if fichiers[0][0] == "monde" else _reforme)(fichiers[0][1])
        return mode, choc, changes, titre
    noms = {k: s["nom"] for k, s in lire_fiche(pays)["secteurs"].items()} | {"tous": "Demande"}
    morceaux = [f"{noms[k]} : {_signe(v[0])} % de demande" for k, v in demande.items() if k != "tous"]
    morceaux += [f"Demande : {_signe(v[0])} %" for k, v in demande.items() if k == "tous"]
    if "taux" in simples:
        morceaux.append(f"Taux des prêts : {_signe(simples['taux'])} point")
    if "banques" in simples:
        morceaux.append(f"Fonds propres des banques : {_signe(-simples['banques'])} point")
    return mode, Choc(demande, **simples), changes, " ; ".join(morceaux)


def lancer_faillites(options: list[str], pays: str = "fr") -> int:
    try:
        mode, choc, changes, titre = lire_options(pays, options)
        c = lire_choix(changes)
        if mode == "controles":
            afficher_controles(pays)
        elif mode == "choix":
            for r in lire_reactions().values():
                bornes = " à ".join(f"{x:g}".replace(".", ",") for x in r.plage)
                print(f"{r.nom} [{r.cle}] : {r.valeur:g}".replace(".", ",") + f", de {bornes}. {r.source}")
        elif mode == "sensibilites":
            print("Demande plus basse de 3 % : défaillances en plus sur deux ans, en %, aux deux bouts de chaque plage\n")
            for nom, bas, haut in sensibilites(pays, RECESSION):
                print(f"{nom:112}{_signe(bas):>7}{_signe(haut):>7}")
        elif choc == SANS_CHOC:
            comparer(pays, c)
        else:
            detailler(pays, c, choc, titre)
    except (ValueError, OSError) as e:
        print(e)
        return 2
    return 0
