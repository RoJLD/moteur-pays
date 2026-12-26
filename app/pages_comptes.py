"""The pages of the books: what every member may see, and the forms of those who keep them."""

import re
from datetime import date, timedelta

from app.comptes import FORMES
from app.html import e, jour
from app.saisie import champs_html
from modules.comptabilite.etats import alertes, bilan, compte_de_resultat, echeances, execution
from modules.comptabilite.livre import Comptes
from modules.comptabilite.regles import ACTIF, CHARGE, DEPENSE, PASSIF, PIED, PRODUIT, RECETTE
from modules.comptabilite.tresorerie import prevoir, retards


def _tableau(titres: list[str], lignes: list[list[str]], total: list[str] | None = None, nom: str = "") -> str:
    entete = "".join(f'<th scope="col">{e(x)}</th>' for x in titres)
    corps = "".join(f'<tr><th scope="row">{e(x[0])}</th>{"".join(f"<td>{e(y)}</td>" for y in x[1:])}</tr>' for x in lignes)
    if total:
        corps += f'<tr><th scope="row">{e(total[0])}</th>{"".join(f"<td><b>{e(y)}</b></td>" for y in total[1:])}</tr>'
    return f'<div class="defile" tabindex="0" role="region" aria-label="{e(nom or titres[0])}"><table class="comptes"><tr>{entete}</tr>{corps}</table></div>'


class PagesComptes:
    def page_comptes(self, compte: str, annee: int | None = None) -> str:
        g, aujourdhui = self.g, self.g.m.aujourdhui()
        c, formes = g.comptes(compte), g.formes(compte)
        dit = c.regles.ecrire_montant
        corps = "<h1>Comptes</h1>"
        corps += "".join(f'<p class="message">{e(x)}.</p>' for x in echeances(c, aujourdhui))
        if formes:
            corps += self._gestes(formes)
        if not c.exercices:
            corps += "<p>Aucun exercice n'est ouvert : le livre commencera avec le premier.</p>"
            return self.cadre("Comptes", corps, compte, ici="/comptes")
        p = prevoir(c, aujourdhui, aujourdhui + timedelta(days=90))
        corps += f"<h2>Trésorerie</h2><p><b>{dit(p.depart)}</b> aujourd'hui. {dit(p.fin)} dans trois mois, une fois réglé ce qui est dû d'ici là.</p>"
        if p.decouvert:
            corps += f'<p class="message">Il manquera de l\'argent le {jour(p.decouvert)}.</p>'
        if g.tient_les_comptes(compte):
            corps += self._a_regler(c, "reglement" in formes, "degagement" in formes, aujourdhui)
        if annee is None:
            annee = next((a for a, x in c.exercices.items() if x.debut <= aujourdhui <= x.fin), max(c.exercices))
        x = c.exercice(annee)
        if len(c.exercices) > 1:
            corps += (
                '<div class="rangee">'
                + "".join(
                    f'<a class="bouton{" fort" if a == annee else ""}" href="/comptes/{a}"{" aria-current=page" if a == annee else ""}>{e(y.nom)}</a>'
                    for a, y in c.exercices.items()
                )
                + "</div>"
            )
        clos = f"clos le {jour(x.clos)}" if x.clos else "encore ouvert, ces chiffres peuvent changer"
        corps += f"<h2>Exercice {e(x.nom)}</h2><p>Du {jour(x.debut)} au {jour(x.fin)}, {clos}.</p>"
        corps += self._execution(c, annee) + self._resultat_et_bilan(c, annee)
        detail = f'<a class="bouton" href="/comptes/{annee}/livre">Lire le livre</a>' if g.tient_les_comptes(compte) else ""
        corps += (
            f'<div class="rangee"><a class="bouton" href="/comptes/{annee}/comptes.md">Télécharger ces comptes</a>{detail}</div>'
            f"<p><small>{e(c.regles.nom)}. {e(c.regles.source)}. Ce n'est pas un logiciel de comptabilité certifié, et aucun expert-comptable ne l'a relu.</small></p>"
        )
        return self.cadre("Comptes", corps, compte, ici="/comptes")

    @staticmethod
    def _gestes(formes: dict) -> str:
        def liens(courantes: bool) -> str:
            return "".join(
                f'<a class="bouton" href="/comptes/{k}">{e(f.titre)}</a>' for k, f in formes.items() if f.courante == courantes
            )

        corps = f'<div class="rangee">{x}</div>' if (x := liens(True)) else ""
        if autres := liens(False):
            corps += (
                f'<details{"" if x else " open"}><summary>Autres opérations</summary><div class="rangee">{autres}</div></details>'
            )
        return corps

    @staticmethod
    def _a_regler(c: Comptes, regler: bool, degager: bool, aujourdhui: date) -> str:
        dit, corps, tard = c.regles.ecrire_montant, "", {f.numero for f in retards(c, aujourdhui)}
        for sens, titre in ((DEPENSE, "À payer"), (RECETTE, "À recevoir")):
            lignes = ""
            for f in (f for f in c.factures.values() if f.reste and f.sens == sens):
                quand = f", avant le {jour(f.echeance)}" if f.echeance else ""
                retard = ' <span class="statut">en retard</span>' if f.numero in tard else ""
                lien = (
                    f' <a href="/comptes/reglement?sur={f.numero}">{"Régler" if sens == DEPENSE else "Encaisser"}</a>'
                    if regler
                    else ""
                )
                lignes += f"<li><b>{e(f.libelle)}</b>, {dit(f.reste)}{retard}{lien}<br><small>{f.numero}, {e(f.tiers)}{quand}</small></li>"
            corps += f'<h2>{titre}</h2><ul class="liste">{lignes}</ul>' if lignes else ""
        lignes = ""
        for x in (x for x in c.engagements.values() if x.reste):
            lien = f' <a href="/comptes/degagement?sur={x.numero}">Abandonner</a>' if degager else ""
            lignes += (
                f"<li><b>{e(x.objet)}</b>, {dit(x.reste)}{lien}<br><small>{x.numero}, {e(x.tiers)}, {x.poste[0]}</small></li>"
            )
        return corps + (f'<h2>Engagé, pas encore facturé</h2><ul class="liste">{lignes}</ul>' if lignes else "")

    @staticmethod
    def _execution(c: Comptes, annee: int) -> str:
        dit, lignes, corps = c.regles.ecrire_montant, execution(c, annee), ""
        if not c.exercice(annee).vote:
            corps += "<p>Aucun budget n'est inscrit pour cette année.</p>"
        for section, s in c.regles.sections.items():
            for sens, mot in ((RECETTE, "recettes"), (DEPENSE, "dépenses")):
                a_dire = [y for y in lignes if (y.section, y.sens) == (section, sens)]
                if not a_dire:
                    continue
                colonnes = {"prevu": "Prévu", "execute": "Réalisé"} | (
                    {"engage": "Engagé"} if any(y.engage for y in a_dire) else {}
                )
                corps += _tableau(
                    [f"{s.nom}, {mot}", *colonnes.values()],
                    [
                        [y.nom, *(dit(getattr(y, k)) if y.execute_ici or k == "prevu" else "voté seulement" for k in colonnes)]
                        for y in a_dire
                    ],
                    ["Total", *(dit(sum(getattr(y, k) for y in a_dire)) for k in colonnes)],
                )
        return corps + "".join(f'<p class="message">{e(x)}.</p>' for x in alertes(c, annee))

    @staticmethod
    def _resultat_et_bilan(c: Comptes, annee: int) -> str:
        dit, nom, x = c.regles.ecrire_montant, c.regles.nom_compte, c.exercice(annee)
        groupes, resultat = compte_de_resultat(c, annee), c.resultat(annee)
        corps = f"<h2>Résultat</h2><p>{'Déficit' if resultat < 0 else 'Excédent'} de <b>{dit(abs(resultat))}</b>.</p>"
        for nature, titre in ((PRODUIT, "Produits"), (CHARGE, "Charges"), (PIED, "Apports sans argent, pour mémoire")):
            if groupes[nature]:
                total = None if nature == PIED else ["Total", dit(sum(groupes[nature].values()))]
                corps += _tableau(
                    [titre, "Montant"],
                    [[nom(k), dit(abs(m) if nature == PIED else m)] for k, m in groupes[nature].items()],
                    total,
                )
        corps += f"<h2>Bilan au {jour(x.fin)}</h2>"
        for cote, titre in ((ACTIF, "Ce que le groupe possède"), (PASSIF, "D'où vient l'argent")):
            contenu = bilan(c, annee)[cote]
            lignes = [[nom(k) if k else "Résultat de l'exercice ouvert", dit(m)] for k, m in contenu.items()]
            corps += _tableau([titre, "Montant"], lignes, ["Total", dit(sum(contenu.values()))])
        return corps

    def livre(self, compte: str, annee: int) -> str:
        c = self.g.comptes(compte)
        dit, nom, annulable = c.regles.ecrire_montant, c.regles.nom_compte, "annulation" in self.g.formes(compte)
        corps, x = "", c.exercice(annee)
        for numero, piece in reversed(c.pieces.items()):
            p = piece["contenu"]
            if p["annee"] != annee:
                continue
            lignes = [
                [
                    f"{y['compte']} {nom(y['compte'])}",
                    dit(y["debit"]) if y["debit"] else "",
                    dit(y["credit"]) if y["credit"] else "",
                ]
                for y in p["lignes"]
            ]
            projets = {y["projet"] for y in p["lignes"] if y["projet"]}
            preuve = (
                f'<a href="/documents/{p["piece"]}">{e(p["piece"])}</a>' if re.fullmatch(r"D\d+", p["piece"]) else e(p["piece"])
            )
            tiers = f", {e(p['facture']['tiers'])}" if p.get("facture") else ""
            fin = ' <span class="statut">annulée</span>' if numero in c.annulees and not p.get("annule") else ""
            if annulable and numero not in c.annulees and not x.clos:
                fin += f' <a href="/comptes/annulation?sur={numero}">Annuler</a>'
            corps += (
                f"<li><b>{e(p['libelle'])}</b>{fin}<br><small>{numero}, le {jour(piece['jour'])}, par {piece['auteur']}{tiers}, justificatif : {preuve}"
                f"{', projet : ' + e(', '.join(sorted(projets))) if projets else ''}</small>"
                f"<details><summary>Débit et crédit</summary>{_tableau(['Compte', 'Débit', 'Crédit'], lignes, nom=numero)}</details></li>"
            )
        corps = f'<ul class="liste">{corps}</ul>' if corps else "<p>Aucune écriture.</p>"
        corps = f'<h1>Livre {e(x.nom)}</h1><p>Rien ne s\'efface : une erreur se corrige par une écriture contraire.</p>{corps}<p><a href="/comptes">Retour aux comptes</a></p>'
        return self.cadre("Livre", corps, compte, ici="/comptes")

    def operation(self, compte: str, jeton: str, code: str, saisie=None, lignes=None, sur: str = "", message=None) -> str:
        """The form of one thing to do. `sur` is what it is about, when one comes from a link beside it."""
        g, forme = self.g, FORMES[code]
        champs = forme.champs(g.comptes(compte))
        saisie = saisie if saisie is not None else dict.fromkeys(forme.dates, g.m.aujourdhui())
        if sur:
            saisie |= {x.code: y for x in champs for y in x.choix if y.partition(" ")[0] == sur}
        corps = f"<h1>{e(forme.titre)}</h1>" + (f"<p>{e(forme.aide)}</p>" if forme.aide else "")
        corps += self.formulaire(
            f"/comptes/{code}", jeton, champs_html(champs, saisie, lignes) + "<p>", "Inscrire au livre", True
        )
        return self.cadre(forme.titre, corps + '<p><a href="/comptes">Retour aux comptes</a></p>', compte, message, "/comptes")
