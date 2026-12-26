"""The payments that follow a granted request, shown on its page."""

from datetime import date

from app.html import e, jour, paragraphes
from app.saisie import champs_html, lire_montant
from modules.versements.suivi import Suivi


def _mois(d: date) -> str:
    return f"{d:%m/%Y}"


class PagesVersements:
    def _versements(self, code: str, s: Suivi, jeton: str, sienne: bool) -> str:
        g, f, base = self.g, self.formulaire, f"/demandes/{code}"
        aujourdhui = g.m.aujourdhui()
        corps = f"<h2>Versements</h2><p><small>{e(s.regles.nom)}. L'app ne déplace pas d'argent : elle dit ce qui est dû, et garde ce qui a été versé.</small></p>"
        if (mois := s.attendue(aujourdhui)) and sienne:
            corps += f'<p class="message">Le versement de {_mois(mois)} attend votre nouvelle déclaration.</p>'
        elif mois:
            corps += f"<p>Le versement de {_mois(mois)} attend une nouvelle déclaration de la personne.</p>"
        a_verser = g.a_verser(s)
        for x in a_verser:
            (m, du), retenu = next(iter(x["mois"].items())), sum(x["retenues"].values())
            suite = (
                f" ({lire_montant(du)} € dus, dont {lire_montant(round(retenu, 2))} € retenus sur un trop-perçu)"
                if retenu
                else ""
            )
            corps += f"<p>À verser pour {_mois(m)} : <b>{lire_montant(x['net'])} €</b>{suite}.</p>"
        if a_verser and not sienne:
            corps += f(f"{base}/versements", jeton, "", "C'est versé", True)
        elif not a_verser and (suivant := g.prochain_versement(s)):
            corps += f"<p>Prochain versement : le {jour(suivant[0])}, {lire_montant(suivant[2])} € pour {_mois(suivant[1])}.</p>"
        corps += self._historique_versements(s)
        for x in s._tous("trop-perçu"):
            corps += self._trop_percu(base, s, x, jeton, sienne)
        if s._fin():
            return corps
        if sienne:
            corps += f'<p><a class="bouton" href="{base}/declaration">Déclarer ma situation</a></p>'
        contenu = (
            f'<label>À partir du mois du<input type="date" name="mois" value="{aujourdhui}" required></label>'
            '<label>Pourquoi<input type="text" name="motif" required></label><p>'
        )
        return (
            corps + f"<details><summary>Arrêter les versements</summary>{f(f'{base}/arret', jeton, contenu, 'Arrêter')}</details>"
        )

    @staticmethod
    def _historique_versements(s: Suivi) -> str:
        lignes = ""
        for x in reversed(s.evenements):
            genre, detail = x["genre"], ""
            if genre == "versement":
                (m, du), retenu = next(iter(x["mois"].items())), sum(x["retenues"].values())
                quoi, montant = f"Versé pour {_mois(m)}", f"{lire_montant(x['net'])} €"
                detail = f"{lire_montant(du)} € dus, {lire_montant(round(retenu, 2))} € retenus" if retenu else ""
            elif genre == "rappel":
                quoi, montant = "Rappel, versé en plus", f"{lire_montant(x['net'])} €"
                detail = "pour " + ", ".join(_mois(m) for m in x["mois"])
            elif genre == "trop-perçu":
                quoi, montant = f"Trop-perçu {x['code']}", f"{lire_montant(x['montant'])} €"
                detail = "pour " + ", ".join(_mois(m) for m in x["mois"])
            elif genre == "déclaration":
                quoi, montant = f"Déclaration, vraie depuis {_mois(x['depuis'])}", ""
            elif genre == "fin":
                quoi, montant, detail = f"Arrêt à partir de {_mois(x['mois'])}", "", x["motif"]
            else:
                quoi = {"contestation": "Contestation", "réponse": "Réponse, part annulée", "remise": "Remise", "remboursement": "Remboursé",
                        "échéancier": "Retenue convenue, par mois"}[genre] + (f", {x['code']}" if "code" in x else "")  # fmt: skip
                montant = f"{lire_montant(x['montant'])} €" if "montant" in x else ""
                detail = x.get("motif", "")
            petit = f"<br><small>{e(detail)}</small>" if detail else ""
            lignes += f'<tr><th scope="row">{jour(x["jour"])}</th><td>{e(quoi)}{petit}</td><td>{montant}</td></tr>'
        if not lignes:
            return ""
        entete = '<tr><th scope="col">Date</th><th scope="col">Quoi</th><th scope="col">Montant</th></tr>'
        return f'<div class="defile" tabindex="0" role="region" aria-label="Versements passés"><table class="mots">{entete}{lignes}</table></div>'

    def _trop_percu(self, base: str, s: Suivi, x: dict, jeton: str, sienne: bool) -> str:
        code, reste, f = x["code"], s.reste(x["code"]), self.formulaire
        if reste <= 0:
            return ""
        conteste = s._conteste(code)
        corps = f'<div class="lavis"><h2>Trop-perçu {code} : {lire_montant(reste)} € à rendre</h2>'
        corps += f"<p>Reçu en trop pour {', '.join(_mois(m) for m in x['mois'])}, constaté le {jour(x['jour'])}.</p>"
        if conteste:
            motif = [y for y in s._tous("contestation") if y["code"] == code][-1]["motif"]
            arret = " Rien n'est retenu en attendant la réponse." if s.regles.suspensif else ""
            corps += f'<p>Contesté.{arret}</p><div class="alinea">{paragraphes(motif)}</div>'
        elif sienne:
            contenu = (
                self.cache(dette=code)
                + '<label>Ce que vous contestez, et pourquoi<textarea name="motif" required></textarea></label><p>'
            )
            corps += f"<details><summary>Contester</summary>{f(f'{base}/contestation', jeton, contenu, 'Envoyer')}</details>"
        if not sienne:
            gestes = {"repondre": "Répondre à la contestation : part annulée"} if conteste else {}
            gestes |= {
                "rembourser": "Noter un remboursement",
                "remettre": "Faire une remise",
                "convenir": "Convenir d'une retenue par mois",
            }
            choix = self.liste("geste", {"": "Choisir"} | gestes).replace(' id="geste"', "")
            contenu = (
                self.cache(dette=code)
                + f'<label>Ce que vous faites{choix}</label><label>Montant, en €<input type="text" name="montant" inputmode="decimal" required></label>'
                '<label>Pourquoi, pour une réponse ou une remise<textarea name="motif"></textarea></label><p>'
            )
            corps += f(f"{base}/trop-percu", jeton, contenu, "Enregistrer")
        return corps + "</div>"

    def declaration(self, compte: str, jeton: str, code: str, saisie=None, lignes=None, depuis: str = "", message=None) -> str:
        g = self.g
        d = g._la_sienne(compte, code)
        s = g._suivre(code, d)
        aujourdhui = g.m.aujourdhui()
        if saisie is None:
            saisie = s._reponses(aujourdhui.replace(day=1))[0] if aujourdhui >= s.debut else s._demande
        contenu = champs_html(d.demarche.champs, saisie, lignes) + (
            f'<label for="depuis">Vrai depuis le</label><input type="date" name="depuis" id="depuis" value="{e(depuis or aujourdhui)}" required>'
            "<small>C'est le mois entier qui compte. Un mois déjà versé est corrigé : la différence vous est due, ou est à rendre.</small><p>"
        )
        corps = "<h1>Déclarer ma situation</h1><p>Voici vos dernières réponses. Changez ce qui a changé, puis envoyez.</p>"
        corps += self.formulaire(f"/demandes/{code}/declaration", jeton, contenu, "Envoyer ma déclaration", True)
        return self.cadre(
            "Déclarer ma situation",
            corps + f'<p><a href="/demandes/{code}">Retour à la demande</a></p>',
            compte,
            message,
            "/demandes",
        )
