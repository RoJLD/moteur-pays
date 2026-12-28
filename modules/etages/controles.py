"""The four checks of a level, written before its first run."""

from dataclasses import replace
from importlib import import_module

from modules.dette_publique.controles import Controle, Ligne
from modules.etages.essai import Essai, cle_lecteur, fiche, lancer, membres
from modules.etages.etage import additionner, couper, relever


def addition(essai: Essai) -> Controle:
    """The members one by one against the total published for all of them, when the level's reader can give one."""
    e = fiche(essai.etage)
    lecteur = import_module(e["lecteur"])
    if not hasattr(lecteur, "ecarts_au_total"):
        return Controle("Addition", [Ligne("Total publié des membres", "le même", "non publié", "absent")])
    ecarts = lecteur.ecarts_au_total(cle_lecteur(lecteur, essai.etage))
    pire = max(ecarts.values(), key=abs, default=0.0)
    obtenu = f"{len(ecarts)} montants comparés, plus grand écart {pire:.2f}"
    tolere = e.get("tolerance_addition", 1)
    hors = sorted((k for k, v in ecarts.items() if abs(v) > tolere), key=lambda k: -abs(ecarts[k]))
    note = f"{len(hors)} au-delà de la tolérance, les plus grands : {' ; '.join(hors[:3])}" if hors else ""
    return Controle(
        "Addition",
        [
            Ligne(
                "Membres un à un contre le total publié",
                "aucun écart",
                obtenu,
                "ok" if not hors else "echec",
                note,
            )
        ],
    )


def miroir(essai: Essai) -> Controle:
    """What the upper level says it pays against what members say they receive."""
    e = fiche(essai.etage)
    recu = sum(sum(m.recus.values()) for m in membres(essai.etage)) / 1e6
    publie = e.get("miroir")
    lecteur = import_module(e["lecteur"])
    paires = lecteur.miroir(cle_lecteur(lecteur, essai.etage)) if hasattr(lecteur, "miroir") else None
    if paires:
        # Member by member: what the level above says it pays each, against what each says it gets.
        seuil = e.get("tolerance_miroir", 0.01)
        ecarts = {k: (paye - recu) / recu for k, (paye, recu) in paires.items() if recu}
        hors = sorted((k for k, v in ecarts.items() if abs(v) > seuil), key=lambda k: -abs(ecarts[k]))
        paye, recu = (sum(x[i] for x in paires.values()) / 1e6 for i in (0, 1))
        note = f"Le niveau au-dessus dit verser {paye:_.0f} millions et les membres disent recevoir {recu:_.0f}.".replace(
            "_", " "
        )
        if hors:
            note += f" Plus grands écarts : {' ; '.join(f'{k} {100 * ecarts[k]:+.0f} %' for k in hors[:3])}."
        obtenu = f"{len(ecarts) - len(hors)} membres sur {len(ecarts)} à moins de {100 * seuil:.0f} %"
        ligne = Ligne(
            "Ce que le niveau au-dessus dit verser, membre par membre", "le même", obtenu, "echec" if hors else "ok", note
        )
        return Controle("Miroir", [ligne])
    if not publie:
        manque = e.get("miroir_absent", "le budget du niveau au-dessus ne les distingue pas.")
        note = f"Les membres disent recevoir {recu:,.0f} millions ; ".replace(",", " ") + manque
        return Controle("Miroir", [Ligne("Ce que le niveau au-dessus dit verser", "le même", "non publié", "absent", note)])
    ecart = recu - publie["montant"]
    etat = "ok" if abs(ecart) <= publie["tolerance"] else "echec"
    return Controle("Miroir", [Ligne(publie["source"], f"{publie['montant']:.0f}", f"{recu:.0f}", etat)])


def miroir_voisins(etage: str, voisin: str) -> Controle:
    """Kind by kind, what another level says it pays this one against what this one says it gets, wherever both are read."""
    e = fiche(etage)
    lecteur, seuil, lignes = import_module(e["lecteur"]), e.get("tolerance_miroir", 0.01), []
    for sorte, paires in lecteur.miroir_voisins(cle_lecteur(lecteur, etage), voisin).items():
        ecarts = {k: recu - paye for k, (paye, recu) in paires.items() if recu or paye}
        hors = sorted((k for k, x in ecarts.items() if abs(x) > seuil * max(paires[k])), key=lambda k: -abs(ecarts[k]))
        paye, recu = (sum(x[i] for x in paires.values()) / 1e6 for i in (0, 1))
        note = f"{len(ecarts) - len(hors)} sur {len(ecarts)} à moins de {100 * seuil:.0f} %"
        if hors:
            note += f". Plus grands écarts, en millions : {' ; '.join(f'{k} {ecarts[k] / 1e6:+.0f}' for k in hors[:5])}"
        ligne = Ligne(e["voisins"][voisin][sorte]["nom"], f"{paye:.0f}", f"{recu:.0f}", "echec" if hors else "ok", note)
        lignes.append(ligne)
    return Controle(f"Miroir avec {voisin}", lignes)


def arret(essai: Essai) -> Controle:
    avant, apres = lancer(replace(essai, baisses={}, hausses={}))
    etat = "ok" if avant == apres else "echec"
    return Controle(
        "Sans baisse",
        [Ligne("Chaque membre", "ses propres comptes", "identique" if etat == "ok" else "différent", etat)],
        "calcul",
    )


def autre_membre(essai: Essai) -> Controle:
    """Another kind of member under the same roof runs with the same code: the level's file names it."""
    autre = fiche(essai.etage).get("autre_essai")
    if not autre:
        return Controle("Autre membre", [Ligne("Autre sorte de membre", "tourne", "aucune nommée", "absent")], "calcul")
    avant = membres(autre)
    baisses = {k: v for k, v in essai.baisses.items() if k in fiche(autre)["transferts"]}
    apres = [relever(couper(m, baisses), {}) for m in avant]
    total, coupe = additionner(avant, ""), additionner(apres, "")
    attendu = total.recettes - sum(total.recus[k] * part for k, part in baisses.items())
    etat = "ok" if avant and abs(coupe.recettes - attendu) < 1 else "echec"
    return Controle(
        "Autre membre",
        [Ligne(f"{len(avant)} membres de {autre}", "même code, total cohérent", "tourne" if etat == "ok" else "écart", etat)],
        "calcul",
    )


def controler(essai: Essai) -> list[Controle]:
    return [f(essai) for f in (addition, miroir, arret, autre_membre)]
