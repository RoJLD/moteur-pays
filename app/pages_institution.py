"""The pages where an institution is composed: its pieces, their settings, then what they make, to read before it is kept."""

from app.html import e
from app.institution import CARNETS, PIECES, PIECES_AU_DEPART, SANS_LOI, Composee, reglages, reglages_au_depart
from app.saisie import champs_html, lire_saisie, nombre_lignes, valeurs_html
from modules.registres.champs import LISTE, Champ

ALERTE = f'<p class="message">{e(SANS_LOI)}.</p>'
FICHIERS = {"statuts": "Règles de l'institution", "assemblee": "Règles de l'assemblée", "decisions": "Règles des décisions"}


class PagesInstitution:
    def composition_institution(self, compte: str, jeton: str, f, etape: str, message=None, ajoute: str = "") -> str:
        """`f` is the form so far: each page sends back what was typed on the others."""
        deja = self.g.etat.composition
        choix = self._repris(PIECES, f, deja["reponses"]["choix"] if deja else PIECES_AU_DEPART)
        if etape == "reglages":
            titre, suite, bouton, champs = "Régler l'institution", "relire", "Relire", reglages(choix)
            depart = reglages_au_depart(choix) | (deja["reponses"]["valeurs"] if deja else {})
            saisie = self._repris(champs, f, depart)
            lignes = {c.code: nombre_lignes(f, c.code) + (c.code == ajoute) for c in champs if c.type == LISTE}
            corps = "<p>Tout est rempli d'avance. Changez ce que vous voulez.</p>" + champs_html(champs, saisie, lignes)
        elif etape == "relire":
            titre, suite, bouton, champs = "Relire avant de créer", "creer", "Garder ces règles", ()
            corps = self._recapitulatif(choix, lire_saisie(reglages(choix), f), self._composee(compte, f))
        else:
            titre, suite, bouton, champs = "Composer une institution", "reglages", "Continuer", PIECES
            corps = (
                "<p>Une institution, c'est un groupe de membres qui a ses règles : une association, une coopérative, une caisse de quartier. "
                "Choisissez ce qu'elle fait. Vous réglerez les détails à la page suivante.</p>"
            ) + champs_html(PIECES, choix)
        ici = {f"{x}.{c.code}" for c in champs for x in "cn"}
        caches = "".join(
            f'<input type="hidden" name="{e(k)}" value="{e(v)}">'
            for k, vs in f.champs.items()
            if k not in ("jeton", "vers", "ajouter") and ".".join(k.split(".")[:2]) not in ici
            for v in vs
        )
        boutons = f'<p class="rangee"><button class="fort" name="vers" value="{suite}">{bouton}</button>'
        if avant := {"reglages": "pieces", "relire": "reglages"}.get(etape):
            boutons += f'<button name="vers" value="{avant}">Revenir en arrière</button>'
        corps = f"<h1>{titre}</h1>{ALERTE}" + self.formulaire("/institution", jeton, f"{caches}{corps}{boutons}</p>")
        return self.cadre(titre, corps, compte, message, "/association" if deja else "/institution")

    @staticmethod
    def _repris(champs: tuple[Champ, ...], f, depart: dict) -> dict:
        """What was typed, and what is proposed where nothing was asked yet."""
        typees = lire_saisie(champs, f)
        return {c.code: typees[c.code] if {f"c.{c.code}", f"n.{c.code}"} & set(f.champs) else depart.get(c.code) for c in champs}

    def _composee(self, compte: str, f) -> Composee:
        choix = lire_saisie(PIECES, f)
        return self.g.essayer_institution(compte, choix, lire_saisie(reglages(choix), f))[0]

    def _recapitulatif(self, choix: dict, valeurs: dict, x: Composee) -> str:
        fonctions = ""
        for y in valeurs["fonctions"]:
            fait = [titre[0].lower() + titre[1:] for k, (titre, _) in CARNETS.items() if y.get(k)]
            fonctions += f"<li><b>{e(y['f_nom'])}</b> : {e(', '.join(fait) or 'aucun droit dans l’app')}</li>"
        champs = tuple(c for c in reglages(choix) if c.code != "fonctions")
        return (
            f"<h2>Ce qu'elle fait</h2>{valeurs_html(PIECES, choix)}<h2>Ses réglages</h2>{valeurs_html(champs, valeurs)}"
            f'<h2>Qui fait quoi</h2><ul class="liste">{fonctions}</ul>'
            f"<details><summary>Le fichier de règles que cela écrit</summary><pre>{e(x.texte)}</pre></details>"
            "<p>Ces règles sont gardées dans l'histoire du groupe, que rien n'efface. Vous pourrez encore les changer jusqu'à la création de l'institution.</p>"
        )

    def _regles_composees(self, compte: str) -> str:
        """Under the page of an institution composed here: what nobody checked, and the files."""
        if (x := self.g.etat.composition) is None:
            return ""
        liens = "".join(
            f'<li><a href="/institution/{k}.toml">{e(t)}</a></li>' for k, t in FICHIERS.items() if self.fichier_institution(k)
        )
        changer = '<div class="rangee"><a class="bouton" href="/institution">Changer ces règles</a></div>'
        return f"{ALERTE}{changer if self.g.peut_composer(compte) else ''}<details><summary>Ses règles</summary>{self._choix(x)}<ul>{liens}</ul></details>"

    @staticmethod
    def _choix(x: dict) -> str:
        choix, valeurs = x["reponses"]["choix"], x["reponses"]["valeurs"]
        return valeurs_html((*PIECES, *reglages(choix)), choix | valeurs)

    def fichier_institution(self, nom: str) -> str | None:
        x = self.g.etat.composition
        chemins = {"assemblee": "assemblees/institution", "decisions": "actes/institution"}
        return x and (x["texte"] if nom == "statuts" else x["annexes"].get(chemins[nom]))
