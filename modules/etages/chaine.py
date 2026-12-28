"""Levels hung from one another: a change at the top comes down from level to level.

A level's file says, under `[liens]`, which level it hangs from, the kind of money that comes from it, and which member
above each of its members belongs to. A scenario then says what share of its loss a member passes on to its own
members. That share is the scenario's assumption: nothing here says what a government would do.
"""

import tomllib
from dataclasses import dataclass, replace
from pathlib import Path

from modules.dette_publique.controles import Controle, Ligne
from modules.etages.essai import CHAMPS, Essai, fiche, lancer, lire_essai, membres
from modules.etages.etage import Membre


@dataclass(frozen=True)
class Descente:
    de: str  # the level whose members pass on
    vers: str  # the level whose members bear it
    part: float  # share of its loss a member takes off what it hands its own members


@dataclass(frozen=True)
class Chaine:
    essai: Essai  # what changes at the top
    descentes: tuple[Descente, ...]


@dataclass(frozen=True)
class Etat:
    """One level in a chain: its members before, after, and what each lost from above, by the member's name."""

    avant: list[Membre]
    apres: list[Membre]
    recu_en_moins: dict[str, float]
    garde: dict[str, float]  # what each still bears once it has passed on
    sans_parent: tuple[str, ...] = ()


def lien(de: str, vers: str) -> dict:
    liens = fiche(vers).get("liens", {})
    if de not in liens:
        raise ValueError(f"packs/{vers}/etage.toml does not say it hangs from {de}")
    if liens[de]["parent"] != "meme_nom":
        raise ValueError(f"packs/{vers}/etage.toml: the only way known to find a member's parent is `meme_nom`")
    return liens[de]


def est_chaine(chemin: Path) -> bool:
    return "descend" in tomllib.loads(chemin.read_text(encoding="utf-8"))


def lire_chaine(chemin: Path) -> Chaine:
    x = tomllib.loads(chemin.read_text(encoding="utf-8"))
    descentes = tuple(Descente(d["de"], d["vers"], d["part"] / 100) for d in x.get("descend", []))
    if not descentes:
        raise ValueError(f"{chemin.name}: a chain names at least one `[[descend]]`")
    connus, parts = {x["etage"]}, {}
    for d in descentes:
        if d.de not in connus:
            raise ValueError(f"{chemin.name}: {d.de} passes on before anything has come down to it")
        if d.vers in connus:
            raise ValueError(f"{chemin.name}: {d.vers} is reached twice; a level bears from one level above in a chain")
        lien(d.de, d.vers)
        parts[d.de] = parts.get(d.de, 0.0) + d.part
        connus.add(d.vers)
    if hors := [k for k, v in parts.items() if not 0 <= v <= 1 + 1e-9] + [d.vers for d in descentes if d.part < 0]:
        raise ValueError(f"{chemin.name}: shares passed on are between 0 and 100 % of the loss in all: {', '.join(hors)}")
    # The top of the chain is an ordinary scenario on a level: read by the same rules, the chain's own settings aside.
    if inconnus := set(x) - CHAMPS - {"descend"}:
        raise ValueError(f"{chemin.name}: unknown settings: {', '.join(sorted(inconnus))}")
    return Chaine(lire_essai(chemin, ignores={"descend"}), descentes)


def descendre(haut: Etat, bas: list[Membre], sorte: str, part: float) -> tuple[Etat, Etat]:
    """Each member above takes `part` of what it lost off what it hands its member below, never more than it hands."""
    par_nom = {m.nom: m for m in bas}
    apres_haut, garde, apres_bas, moins = [], dict(haut.garde), [], {}
    for m in haut.apres:
        enfant = par_nom.get(m.nom)
        retenu = min(part * haut.recu_en_moins[m.nom], enfant.recus[sorte]) if enfant else 0.0
        apres_haut.append(replace(m, depenses=m.depenses - retenu))
        garde[m.nom] -= retenu
        if enfant:
            moins[enfant.nom] = retenu
    parents = {m.nom for m in haut.avant}
    for m in bas:
        retenu = moins.get(m.nom, 0.0)
        apres_bas.append(replace(m, recettes=m.recettes - retenu, recus=m.recus | {sorte: m.recus[sorte] - retenu}))
    bas_etat = Etat(bas, apres_bas, {m.nom: moins.get(m.nom, 0.0) for m in bas}, {m.nom: moins.get(m.nom, 0.0) for m in bas},
                    tuple(m.nom for m in bas if m.nom not in parents))  # fmt: skip
    return replace(haut, apres=apres_haut, garde=garde), bas_etat


def lancer_chaine(chaine: Chaine) -> dict[str, Etat]:
    """Every level of the chain, top first, once each member has passed on what the scenario says."""
    avant, apres = lancer(chaine.essai)
    perdu = {a.nom: a.epargne - b.epargne for a, b in zip(avant, apres, strict=True)}
    etats = {chaine.essai.etage: Etat(avant, apres, perdu, dict(perdu))}
    for d in chaine.descentes:
        etats[d.de], etats[d.vers] = descendre(etats[d.de], membres(d.vers), lien(d.de, d.vers)["sorte"], d.part)
    return etats


def controler_chaine(chaine: Chaine) -> list[Controle]:
    """Three checks of the calculation, written before the first run, and one on what the files can link."""
    etats = lancer_chaine(chaine)
    haut = chaine.essai.etage
    perdu = sum(etats[haut].recu_en_moins.values())
    porte = sum(sum(e.garde.values()) for e in etats.values())
    conserve = Ligne("Ce qui est perdu en haut contre ce que tous portent à la fin", f"{perdu / 1e6:.0f}", f"{porte / 1e6:.0f}",
                     "ok" if abs(perdu - porte) < 1 else "echec")  # fmt: skip
    rien = lancer_chaine(replace(chaine, descentes=tuple(replace(d, part=0.0) for d in chaine.descentes)))
    intacts = all(rien[d.vers].avant == rien[d.vers].apres for d in chaine.descentes)
    seul = lancer(chaine.essai)[1] == rien[haut].apres
    arret = Ligne("Avec des parts à zéro", "rien ne descend, le haut est l'essai seul", "identique" if intacts and seul else "différent",
                  "ok" if intacts and seul else "echec")  # fmt: skip
    bornes = all(b.recus[k] >= -1e-6 for e in etats.values() for b in e.apres for k in b.recus)
    plancher = Ligne("Ce que chacun reçoit après", "jamais négatif", "tenu" if bornes else "négatif", "ok" if bornes else "echec")
    lignes = []
    for d in chaine.descentes:
        e = etats[d.vers]
        parents = {m.nom for m in etats[d.de].avant}
        sans_enfant = sorted(parents - {m.nom for m in e.avant})
        note = "; ".join(
            x for x in (
                f"sans membre au-dessus : {', '.join(e.sans_parent)}" if e.sans_parent else "",
                f"au-dessus sans membre ici, qui gardent donc leur part : {', '.join(sans_enfant)}" if sans_enfant else "",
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
    ]
