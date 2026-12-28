"""The trial's six checks: what linking countries must not break, and what it must get right."""

import time
from dataclasses import replace

from modules.dette_publique.controles import Controle, Ligne
from modules.dette_publique.dynamique import projeter
from modules.dette_publique.scenarios import charger_pack
from modules.monde.essai import Essai, calendrier, changes, construire, lancer
from packs.monde import donnees

TOLERANCE_COMMERCE = 1e-9  # share of the trade linked
TOLERANCE_MIROIR = 0.001  # millions of US dollars, the precision of the table


def _etat(vrai: bool) -> str:
    return "ok" if vrai else "echec"


def seuls(essai: Essai, multiplicateur: float) -> Controle:
    """Links off, the layer must hand back what each country computes without it."""
    monde, _, _ = lancer(essai, liens=False, multiplicateur=multiplicateur)
    pays, _ = construire(essai, multiplicateur)
    lignes = []
    for code, p in pays.items():
        choc = code in essai.chocs or code in essai.chocs_taux
        # Without a shock of its own, the country is compared with the baseline every other command prints.
        attendu = p.seul() if choc else projeter(p.depart, p.trajectoire)
        pire = max(abs(a.dette - b.dette) for a, b in zip(monde.rendus[code].detail, attendu, strict=True))
        objet = f"{charger_pack(code).NOM}, dette de chaque année" + (", avec son propre choc" if choc else ", fil de l'eau")
        lignes.append(Ligne(objet, "écart nul", "écart nul" if pire == 0 else f"{pire:.3g} M", _etat(pire == 0)))
    return Controle("Liens éteints, chaque pays rend ses chiffres d'aujourd'hui", lignes, "calcul")


def coherence(essai: Essai, multiplicateur: float) -> Controle:
    monde, annees, matrice = lancer(essai, multiplicateur=multiplicateur)
    pire = max(monde.ecarts, key=abs)
    eteint = max(lancer(essai, liens=False, multiplicateur=multiplicateur)[0].ecarts, key=abs)
    miroir = max(abs(v) for v in miroirs(essai).values())
    return Controle(
        "Les exportations du monde égalent ses importations",
        [
            Ligne(f"Ventes déclarées par un pays et achats déclarés par l'autre, {matrice.annee}", "écart nul",
                  f"{miroir:.3f} M$ au plus", _etat(miroir <= TOLERANCE_MIROIR)),
            Ligne(f"Exportations moins importations des {len(essai.pays)} pays et du reste du monde, {annees[0]} à {annees[-1]}",
                  "écart nul", f"{abs(pire):.2g} M$ au plus", _etat(abs(pire) <= TOLERANCE_COMMERCE * monde.commerce),
                  "Liens éteints, " + f"{abs(eteint):,.0f}".replace(",", " ") + " M$ d'importations n'ont aucun vendeur"),
        ],
        "calcul",
    )  # fmt: skip


def miroirs(essai: Essai) -> dict[tuple[str, str], float]:
    """For each pair, what the seller reports minus what the buyer reports."""
    iso = {donnees.registre()[c]["iso"] for c in essai.pays}
    v = {(x["MEASURE"], x["REF_AREA"], x["COUNTERPART_AREA"]): float(x["OBS_VALUE"])
         for x in donnees.DOSSIER.lire_table("commerce") if int(x["TIME_PERIOD"]) == essai.annee_commerce}  # fmt: skip
    return {(a, b): v["EXGR", a, b] - v["IMGR", b, a] for a in iso for b in iso if a != b}


def arret(essai: Essai, multiplicateur: float) -> Controle:
    debut = time.perf_counter()
    try:
        monde, _, _ = lancer(essai, multiplicateur=multiplicateur)
        obtenu, etat = f"{monde.tours} tours en {1000 * (time.perf_counter() - debut):.0f} ms", "ok"
    except RuntimeError as e:
        obtenu, etat = str(e), "echec"
    return Controle("La boucle s'arrête", [Ligne("Les pays s'accordent", "moins de 200 tours", obtenu, etat)], "calcul")


def ajout(essai: Essai, multiplicateur: float) -> Controle:
    """A country joins through the scenario alone: nothing in `modules/monde` knows it."""
    nom = "Un pays s'ajoute sans toucher à la couche monde"
    if essai.ajout is None or essai.ajout in essai.pays:
        return Controle(nom, [Ligne("Pays ajouté", "un de plus", "aucun dans le scénario", "absent")], "calcul")
    try:
        monde, _, _ = lancer(replace(essai, pays=(*essai.pays, essai.ajout)), multiplicateur=multiplicateur)
        tient = abs(max(monde.ecarts, key=abs)) <= TOLERANCE_COMMERCE * monde.commerce
        obtenu, etat = f"{monde.tours} tours, le monde boucle" if tient else "le monde ne boucle plus", _etat(tient)
    except (RuntimeError, ValueError, KeyError) as e:
        obtenu, etat = str(e), "echec"
    note = "Les liens passent en parts des exportations : aucun taux de change n'est utilisé"
    objet = f"{charger_pack(essai.ajout).NOM}, par le fichier de scénario"
    return Controle(nom, [Ligne(objet, "tourne et boucle", obtenu, etat, note)], "calcul")


def effet(essai: Essai, multiplicateur: float) -> float:
    """GDP of the reference's country, in % away from its path, averaged over the reference's years."""
    r = essai.reference
    monde = lancer(essai, multiplicateur=multiplicateur)[0]
    seul = lancer(replace(essai, chocs={}, chocs_taux={}), liens=False, multiplicateur=multiplicateur)[0].rendus[r.pays].detail
    ecarts = [100 * (a.pib / b.pib - 1) for a, b in zip(monde.rendus[r.pays].detail, seul, strict=True) if a.annee in r.annees]
    return sum(ecarts) / len(ecarts)


def ordre_de_grandeur(essai: Essai, multiplicateur: float) -> Controle:
    nom = "L'effet a l'ordre de grandeur d'une estimation publiée"
    if (r := essai.reference) is None:
        return Controle(nom, [Ligne("Estimation extérieure", "une référence", "aucune dans le scénario", "absent")], "calcul")
    obtenu = effet(essai, multiplicateur)
    return Controle(
        nom,
        [Ligne(f"PIB, {charger_pack(r.pays).NOM}, moyenne {r.annees[0]} à {r.annees[-1]}", f"entre {r.bas:.2f} et {r.haut:.2f} %".replace(".", ","),
               f"{obtenu:.3f} %".replace(".", ","), _etat(r.bas < obtenu <= r.haut), f"Repère : {r.repere} %. {r.source}")],
        "calcul",
    )  # fmt: skip


def monnaies(essai: Essai, multiplicateur: float) -> Controle:
    """Currencies that move must leave alone what they have no hold on."""
    nom = "Une monnaie qui bouge ne touche que ce qui change de monnaie"
    annees = calendrier(essai)
    en_jeu = changes(essai, annees)
    if en_jeu is None or not en_jeu.cours:
        return Controle(nom, [Ligne("Monnaie qui bouge", "une au moins", "aucune dans le scénario", "absent")], "calcul")
    sans = lancer(
        replace(essai, cours={}, canaux=tuple(c for c in essai.canaux if c != "taux_change")), multiplicateur=multiplicateur
    )[0]
    nul = replace(essai, hypotheses=essai.hypotheses | {"elasticite_commerce_change": 0.0, "repercussion_change_prix": 0.0})
    eteint = lancer(nul, multiplicateur=multiplicateur)[0]
    pire = max(
        abs(a.dette - b.dette) for c in essai.pays for a, b in zip(eteint.rendus[c].detail, sans.rendus[c].detail, strict=True)
    )
    # Alone in the world with those who share its currency, a country sees no price move.
    entre_soi = replace(en_jeu, ventes_au_reste={}, achats_au_reste={})
    memes = {m: [c for c in essai.pays if en_jeu.monnaies[c] == m] for m in en_jeu.cours}
    dedans = max(
        (abs(ecart) for m, pays in memes.items() for c in pays for i in range(len(annees))
         for part, ecart in entre_soi._ecarts(c, {p: 1.0 for p in pays if p != c}, {}, i)[:-1]),
        default=0.0,
    )  # fmt: skip
    return Controle(
        nom,
        [
            Ligne("Dette de chaque pays, réactions des échanges et des prix mises à zéro", "celle du scénario sans monnaie qui bouge",
                  "écart nul" if pire == 0 else f"{pire:.3g} M", _etat(pire == 0)),
            Ligne("Change entre deux pays de la même monnaie", "nul", "nul" if dedans == 0 else f"{dedans:.3g}", _etat(dedans == 0)),
        ],
        "calcul",
    )  # fmt: skip


def controler(essai: Essai, multiplicateur: float) -> list[Controle]:
    return [f(essai, multiplicateur) for f in (seuls, coherence, arret, ajout, ordre_de_grandeur, monnaies)]
