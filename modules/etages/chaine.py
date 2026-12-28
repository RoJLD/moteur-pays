"""Levels hung from one another: a change at the top comes down from level to level.

A level's file says, under `[liens]`, which level it hangs from, the kind of money that comes from it, and which member
above each of its members belongs to. A scenario then says what share of its loss a member passes on to its own
members. That share is the scenario's assumption: nothing here says what a government would do.
"""

import tomllib
from dataclasses import dataclass, replace
from pathlib import Path

from modules.dette_publique.controles import Controle, Ligne
from modules.etages.controles import miroir_voisins
from modules.etages.essai import CHAMPS, Essai, fiche, lancer, lire_essai, membres
from modules.etages.etage import Membre, retirer


@dataclass(frozen=True)
class Descente:
    de: str  # the level whose members pass on
    vers: str  # the level whose members bear it
    part: float | None  # share of its loss a member takes off what it hands its own members; None when `repartit` says it


@dataclass(frozen=True)
class Chaine:
    essai: Essai  # what changes at the top
    descentes: tuple[Descente, ...]
    # By level: the share of its loss a member passes on in all, split among the levels below it in proportion to what
    # it hands each. A level is either here or gives a share to each of its steps, never both.
    repartit: tuple[tuple[str, float], ...] = ()


@dataclass(frozen=True)
class Etat:
    """One level in a chain: its members before, after, and what each lost from above, by the member's name."""

    avant: list[Membre]
    apres: list[Membre]
    recu_en_moins: dict[str, float]
    garde: dict[str, float]  # what each still bears once it has passed on
    sans_parent: tuple[str, ...] = ()


MEME_NOM = "meme_nom"  # a member hangs from the member above that has its name; any other word names one member above
MEME_CLE = "meme_cle"  # or from the one its source files under the same code


def lien(de: str, vers: str) -> dict:
    """How a level hangs from another: the kinds of money that come from it, and how a member finds its parent."""
    liens = fiche(vers).get("liens", {})
    if de not in liens:
        raise ValueError(f"packs/{vers}/etage.toml does not say it hangs from {de}")
    x = liens[de]
    sortes = tuple(x["sortes"]) if "sortes" in x else (x["sorte"],)
    # The money comes from the level's upper one, or from another it names under `[voisins]`.
    voisin = de if de in fiche(vers).get("voisins", {}) else None
    connues = {k for k, f in fiche(vers)["voisins"][de].items() if f["courant"]} if voisin else set(fiche(vers)["transferts"])
    if inconnues := set(sortes) - connues:
        raise ValueError(
            f"packs/{vers}/etage.toml: a link names transfers the level does not have: {', '.join(sorted(inconnues))}"
        )
    return {"sortes": sortes, "parent": x["parent"], "voisin": voisin}


def _parents(x: dict, bas: list[Membre], haut: list[Membre]) -> dict[str, str]:
    """For each member, by its name, the one above it hangs from; nothing when its source names none that is there."""
    par_cle = {h.cle: h.nom for h in haut} if x["parent"] == MEME_CLE else {}
    fixe = None if x["parent"] in (MEME_CLE, MEME_NOM) else x["parent"]
    return {m.nom: fixe or (par_cle.get(m.cle, "") if x["parent"] == MEME_CLE else m.nom) for m in bas}


def _recus(x: dict, m: Membre) -> dict[str, float]:
    """What the level above hands a member, by the link's kinds."""
    tout = m.voisins[x["voisin"]] if x["voisin"] else m.recus
    return {k: tout[k] for k in x["sortes"]}


def _verse(x: dict, m: Membre) -> float:
    return sum(_recus(x, m).values())


def est_chaine(chemin: Path) -> bool:
    return "descend" in tomllib.loads(chemin.read_text(encoding="utf-8"))


def lire_chaine(chemin: Path) -> Chaine:
    x = tomllib.loads(chemin.read_text(encoding="utf-8"))
    repartit = {k: v["part"] / 100 for k, v in x.get("repartit", {}).items()}
    descentes = tuple(Descente(d["de"], d["vers"], d["part"] / 100 if "part" in d else None) for d in x.get("descend", []))
    if not descentes:
        raise ValueError(f"{chemin.name}: a chain names at least one `[[descend]]`")
    connus, parts = {x["etage"]}, dict(repartit)
    if inconnus := set(repartit) - {d.de for d in descentes}:
        raise ValueError(f"{chemin.name}: `repartit` names a level nothing comes down from: {', '.join(sorted(inconnus))}")
    for d in descentes:
        if (d.part is None) != (d.de in repartit):
            raise ValueError(f"{chemin.name}: a step from {d.de} has its own `part`, or the level has `repartit`, not both")
        if d.de not in connus:
            raise ValueError(f"{chemin.name}: {d.de} passes on before anything has come down to it")
        if d.vers in connus:
            raise ValueError(f"{chemin.name}: {d.vers} is reached twice; a level bears from one level above in a chain")
        lien(d.de, d.vers)
        parts[d.de] = parts.get(d.de, 0.0) + (d.part or 0.0)
        connus.add(d.vers)
    if hors := [k for k, v in parts.items() if not 0 <= v <= 1 + 1e-9] + [
        d.vers for d in descentes if d.part is not None and d.part < 0
    ]:
        raise ValueError(f"{chemin.name}: shares passed on are between 0 and 100 % of the loss in all: {', '.join(hors)}")
    # The top of the chain is an ordinary scenario on a level: read by the same rules, the chain's own settings aside.
    if inconnus := set(x) - CHAMPS - {"descend", "repartit"}:
        raise ValueError(f"{chemin.name}: unknown settings: {', '.join(sorted(inconnus))}")
    return Chaine(lire_essai(chemin, ignores={"descend", "repartit"}), descentes, tuple(sorted(repartit.items())))


def descendre(haut: Etat, bas: list[Membre], x: dict, parts: dict[str, float]) -> tuple[Etat, Etat]:
    """Each member above takes its share of what it lost off what it hands its members below, never more than it hands.

    Among several members below, and among several kinds of money, it is taken in proportion to what each gets.
    """
    siens: dict[str, list[Membre]] = {}
    parent = _parents(x, bas, haut.avant)
    for m in bas:
        siens.setdefault(parent[m.nom], []).append(m)
    apres_haut, garde, moins = [], dict(haut.garde), {}
    for m in haut.apres:
        tout = sum(_verse(x, enfant) for enfant in siens.get(m.nom, []))
        retenu = min(parts[m.nom] * haut.recu_en_moins[m.nom], tout)
        apres_haut.append(replace(m, depenses=m.depenses - retenu))
        garde[m.nom] -= retenu
        for enfant in siens.get(m.nom, []):
            moins[enfant.nom] = retenu * _verse(x, enfant) / tout if tout else 0.0
    apres_bas = []
    for m in bas:
        retenu, verse = moins.get(m.nom, 0.0), _verse(x, m)
        apres_bas.append(retirer(m, x["voisin"], {k: retenu * r / verse if verse else 0.0 for k, r in _recus(x, m).items()}))
    porte = {m.nom: moins.get(m.nom, 0.0) for m in bas}
    parents = {m.nom for m in haut.avant}
    sans_parent = tuple(m.nom for m in bas if parent[m.nom] not in parents)
    return replace(haut, apres=apres_haut, garde=garde), Etat(bas, apres_bas, porte, dict(porte), sans_parent)


def lancer_chaine(chaine: Chaine) -> dict[str, Etat]:
    """Every level of the chain, top first, once each member has passed on what the scenario says."""
    avant, apres = lancer(chaine.essai)
    perdu = {a.nom: a.epargne - b.epargne for a, b in zip(avant, apres, strict=True)}
    etats = {chaine.essai.etage: Etat(avant, apres, perdu, dict(perdu))}
    repartit = dict(chaine.repartit)
    for d in chaine.descentes:
        if d.part is not None:
            parts = dict.fromkeys(etats[d.de].recu_en_moins, d.part)
        else:
            parts = _en_proportion(chaine, d, repartit[d.de], list(etats[d.de].recu_en_moins))
        etats[d.de], etats[d.vers] = descendre(etats[d.de], membres(d.vers), lien(d.de, d.vers), parts)
    return etats


def _en_proportion(chaine: Chaine, d: Descente, part: float, parents: list[str]) -> dict[str, float]:
    """For each member above, the share of its loss that goes to this level: what it hands here over what it hands every
    level below it that the chain names."""
    verse_ici, verse_partout = dict.fromkeys(parents, 0.0), dict.fromkeys(parents, 0.0)
    for autre in chaine.descentes:
        if autre.de == d.de:
            x, bas = lien(autre.de, autre.vers), membres(autre.vers)
            siens = _parents(x, bas, membres(autre.de))
            for m in bas:
                if (parent := siens[m.nom]) in verse_partout:
                    verse_partout[parent] += _verse(x, m)
                    if autre.vers == d.vers:
                        verse_ici[parent] += _verse(x, m)
    return {nom: part * verse_ici[nom] / tout if tout else 0.0 for nom, tout in verse_partout.items()}


def _liste(noms: list[str]) -> str:
    return ", ".join(noms) if len(noms) <= 8 else f"{len(noms)} membres, dont {', '.join(noms[:3])}"


def controler_chaine(chaine: Chaine) -> list[Controle]:
    """Three checks of the calculation, written before the first run, and one on what the files can link."""
    etats = lancer_chaine(chaine)
    haut = chaine.essai.etage
    perdu = sum(etats[haut].recu_en_moins.values())
    porte = sum(sum(e.garde.values()) for e in etats.values())
    conserve = Ligne("Ce qui est perdu en haut contre ce que tous portent à la fin", f"{perdu / 1e6:.0f}", f"{porte / 1e6:.0f}",
                     "ok" if abs(perdu - porte) < 1 else "echec")  # fmt: skip
    rien = lancer_chaine(replace(chaine, descentes=tuple(replace(d, part=0.0) for d in chaine.descentes), repartit=()))
    intacts = all(rien[d.vers].avant == rien[d.vers].apres for d in chaine.descentes)
    seul = lancer(chaine.essai)[1] == rien[haut].apres
    arret = Ligne("Avec des parts à zéro", "rien ne descend, le haut est l'essai seul", "identique" if intacts and seul else "différent",
                  "ok" if intacts and seul else "echec")  # fmt: skip
    # A member whose own accounts already show less than nothing keeps it: the check is on what the chain takes.
    bornes = all(
        apres[k] >= min(0.0, avant[k]) - 1e-6
        for e in etats.values()
        for a, b in zip(e.avant, e.apres, strict=True)
        for avant, apres in ((a.recus, b.recus), *((a.voisins[v], b.voisins[v]) for v in b.voisins))
        for k in apres
    )
    plancher = Ligne(
        "Ce que chacun reçoit après", "jamais rendu négatif", "tenu" if bornes else "négatif", "ok" if bornes else "echec"
    )
    lignes = []
    for d in chaine.descentes:
        e = etats[d.vers]
        x = lien(d.de, d.vers)
        parents = {m.nom for m in etats[d.de].avant}
        sans_enfant = sorted(parents - set(_parents(x, e.avant, etats[d.de].avant).values()))
        garde = "" if d.part is None else ", qui gardent donc leur part"
        note = "; ".join(
            x for x in (
                f"sans membre au-dessus : {_liste(list(e.sans_parent))}" if e.sans_parent else "",
                f"au-dessus sans membre ici{garde} : {_liste(sans_enfant)}" if sans_enfant else "",
            ) if x
        )  # fmt: skip
        relies = len(e.avant) - len(e.sans_parent)
        lignes.append(Ligne(f"{d.vers} sous {d.de}", "chaque membre a le sien au-dessus", f"{relies} membres sur {len(e.avant)}",
                            "ok" if not e.sans_parent and not sans_enfant else "absent", note))  # fmt: skip
    return [
        Controle("Conservation", [conserve], "calcul"),
        Controle("Parts à zéro", [arret], "calcul"),
        Controle("Plancher", [plancher], "calcul"),
        Controle("Liens", lignes),
        *(miroir_voisins(d.vers, d.de) for d in chaine.descentes if d.de in fiche(d.vers).get("voisins", {})),
    ]
