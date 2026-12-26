"""The box of each person: what waits for them, what is new, and their letters with the group."""

from app.avis import Avis
from app.courrier import CORRESPONDRE, Fil
from app.html import e, jour, paragraphes


def _dire(texte: str) -> str:
    """Quotation marks stay with their words at the end of a line."""
    return e(texte.replace("« ", "«\u00a0").replace(" »", "\u00a0»"))


class PagesBoite:
    def nombre_boite(self, compte: str) -> int:
        return len(self.g.avis_de(compte)[0]) + len(self.g.attentes(compte)) + self.g.courrier_a_lire(compte)

    def _avis(self, avis: list[Avis]) -> str:
        lignes = "".join(f'<li><a href="{a.lien}">{_dire(a.texte)}</a><br><small>{jour(a.jour)}</small></li>' for a in avis)
        return f'<ul class="liste">{lignes}</ul>'

    def boite(self, compte: str, jeton: str) -> str:
        neufs, vus = self.g.avis_de(compte)
        corps = "<h1>Ma boîte</h1><h2>À faire</h2>"
        taches = "".join(
            f'<li><a href="{t.lien}">{_dire(t.texte)}</a>{f"<br><small>avant la fin du {jour(t.avant)}</small>" if t.avant else ""}</li>'
            for t in self.g.attentes(compte)
        )
        corps += f'<ul class="liste">{taches}</ul>' if taches else "<p>Rien ne vous attend.</p>"
        corps += "<h2>Nouveau</h2>"
        if neufs:
            corps += self._avis(neufs) + self.formulaire(
                "/boite/lu", jeton, self.cache(rang=str(neufs[0].rang)), "Tout marquer comme lu"
            )
        else:
            corps += "<p>Rien de nouveau.</p>"
        if vus:
            corps += f"<details><summary>Déjà vu</summary>{self._avis(vus)}</details>"
        seulement_moi = self.g.m.lecture(compte)[1]
        reglage = self.formulaire(
            "/boite/reglage",
            jeton,
            self.cache(moi="" if seulement_moi else "oui"),
            "Me signaler aussi la vie du groupe" if seulement_moi else "Ne me signaler que ce qui me concerne",
        )
        corps += f'<div class="rangee">{reglage}</div>'
        if self.g.courrier_prevu():
            corps += self._courrier(compte)
        corps += (
            "<p><small>Cette boîte est le seul endroit où le groupe vous prévient : l'app n'envoie ni e-mail, ni SMS.</small></p>"
        )
        return self.cadre("Ma boîte", corps, compte, ici="/boite")

    def _fils(self, fils: list[Fil], pour_le_groupe: bool) -> str:
        lignes = ""
        for f in fils:
            etat = "terminé" if f.clos else "à lire" if f.a_lire(pour_le_groupe) else ""
            etat = f' <span class="statut">{etat}</span>' if etat else ""
            avec = f"{f.personne}, " if pour_le_groupe else ""
            lignes += f'<li><a href="/courrier/{f.code}">{e(f.objet)}</a>{etat}<br><small>{avec}{jour(f.messages[-1].instant)}</small></li>'
        return f'<ul class="liste">{lignes}</ul>' if lignes else "<p>Aucun échange.</p>"

    def _courrier(self, compte: str) -> str:
        corps = "<h2>Mon courrier avec le groupe</h2>" + self._fils(self.g.fils_de(compte), False)
        corps += '<div class="rangee"><a class="bouton" href="/courrier/nouveau">Écrire au groupe</a></div>'
        if self.g.peut(compte, CORRESPONDRE):
            corps += "<h2>Courrier reçu par le groupe</h2>" + self._fils(self.g.fils_du_groupe(compte), True)
            corps += '<div class="rangee"><a class="bouton" href="/courrier/nouveau?a=membre">Écrire à une personne</a></div>'
        return corps

    def nouveau_courrier(self, compte: str, jeton: str, a_un_membre: bool, saisie=None, message=None) -> str:
        s, titre, contenu = saisie or {}, "Écrire au groupe", ""
        qui = "Les personnes qui tiennent le courrier du groupe vous liront et vous répondront ici. Les autres membres ne verront rien."
        if a_un_membre:
            autres = {c: n for c, n in self.g.m.noms().items() if c != compte}
            titre, qui = "Écrire à une personne", "Vous écrivez pour le groupe, et votre nom sera visible."
            contenu = f'<label for="personne">À qui</label>{self.liste("personne", autres, s.get("personne"))}'
        contenu += self.champ("objet", "Objet", s.get("objet", "")) + self.champ(
            "texte", "Message", s.get("texte", ""), lignes="petit"
        )
        corps = f"<h1>{titre}</h1><p>{qui}</p>" + self.formulaire("/courrier", jeton, contenu + "<p>", "Envoyer", True)
        return self.cadre(titre, corps, compte, message)

    def fil(self, compte: str, jeton: str, f: Fil, saisie: str = "", message=None) -> str:
        corps = f"<h1>{e(f.objet)}</h1><p><small>Entre {f.personne} et le groupe. Chaque ouverture par le groupe est notée dans le journal de cette personne.</small></p>"
        for x in f.messages:
            qui = f"{x.auteur}, pour le groupe" if x.du_groupe else x.auteur
            corps += f'<div class="avis"><small>{qui}, le {jour(x.instant)}</small>{paragraphes(x.texte)}</div>'
        if f.clos:
            corps += "<p>Cet échange est terminé.</p>"
        else:
            corps += self.formulaire(
                f"/courrier/{f.code}", jeton, self.champ("texte", "Répondre", saisie, lignes="petit") + "<p>", "Envoyer", True
            )
            corps += (
                f'<div class="rangee">{self.formulaire(f"/courrier/{f.code}/terminer", jeton, "", "Terminer cet échange")}</div>'
            )
        return self.cadre(f.objet, corps + '<p><a href="/boite">Revenir à ma boîte</a></p>', compte, message)
