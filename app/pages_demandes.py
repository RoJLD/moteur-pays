"""The pages of requests: what the group offers, one's own requests, and those to answer."""

from datetime import date, timedelta

from app.documents import FICHIER_MAX
from app.html import duree, e, jour, paragraphes
from app.pages_documents import taille
from app.saisie import champs_html, lire_montant, valeurs_html
from modules.demarches.dossier import (
    ACCEPTATION,
    ACCORD,
    ACCORDE,
    BROUILLON,
    EN_RETARD,
    INCOMPLET,
    REFUSE,
    REJET,
    Demarche,
    Dossier,
)
from modules.demarches.droit import Examen
from modules.reglement import Irregularite

NOMS = {
    "dépôt": "Demande déposée",
    "pièces reçues": "Pièces envoyées",
    "pièces demandées": "Pièces demandées",
    "retrait": "Demande retirée",
    "étape": "Étape franchie",
    "décision": "Décision",
    "recours": "Recours formé",
    "réponse au recours": "Réponse au recours",
}
SILENCE = {
    ACCEPTATION: "Sans réponse d'ici là, la demande est acceptée.",
    REJET: "Sans réponse d'ici là, la demande est refusée, et vous pouvez former un recours.",
}


class PagesDemandes:
    def demandes(self, compte: str, jeton: str, message=None) -> str:
        g, aujourdhui = self.g, self.g.m.aujourdhui()
        ouvertes = {c: x for c, x in g.etat.demarches.items() if x.ouverte}
        organise = g.peut(compte, "organiser")
        corps = "<h1>Demandes</h1>"
        if g.peut(compte, "instruire"):
            a_instruire = g.demandes_a_instruire(compte)
            attendent = {c: d for c, d in a_instruire.items() if g.en_attente(d)}
            closes = {c: d for c, d in a_instruire.items() if c not in attendent}
            corps += "<h2>À instruire</h2>" + (
                self._liste_demandes(attendent, aujourdhui, True) or "<p>Aucune demande n'attend de réponse.</p>"
            )
            if closes:
                corps += (
                    f"<details><summary>Demandes terminées</summary>{self._liste_demandes(closes, aujourdhui, True)}</details>"
                )
        corps += "<h2>Vos demandes</h2>" + (
            self._liste_demandes(g.mes_demandes(compte), aujourdhui) or "<p>Aucune demande pour l'instant.</p>"
        )
        lignes = ""
        for code, x in ouvertes.items():
            d = x.demarche
            fermer = f"<small>réponse en {duree(d.delai)}</small>"
            if organise:
                fermer += self.formulaire(f"/demarches/{code}/fermer", jeton, "", "Ne plus proposer")
            lignes += f'<li><a href="/demarches/{e(code)}">{e(d.nom)}</a><br>{fermer}</li>'
        corps += "<h2>Faire une demande</h2>" + (
            f'<ul class="liste">{lignes}</ul>' if lignes else "<p>Le groupe ne propose aucune démarche pour l'instant.</p>"
        )
        if organise and (possibles := g.demarches_possibles()):
            contenu = f'<label for="code">Démarche</label>{self.liste("code", possibles)}<p>'
            corps += f"<details><summary>Proposer une démarche</summary><p>Ses règles sont copiées dans le groupe. Relisez-les avant : un exemple n'engage personne tant qu'il n'est pas adapté.</p>{self.formulaire('/demarches', jeton, contenu, 'Proposer')}</details>"
        if g.etat.echanges:
            corps += '<p><a href="/echanges">Ce qui est lu dans les registres pour répondre, et sur vous</a></p>'
        return self.cadre("Demandes", corps, compte, message, "/demandes")

    @staticmethod
    def _liste_demandes(demandes: dict[str, Dossier], aujourdhui: date, qui: bool = False) -> str:
        lignes = ""
        for code, d in demandes.items():
            etat = d.etat(aujourdhui)
            suite = f", réponse attendue avant la fin du {jour(etat.limite)}" if etat.limite else ""
            de = f"{d.demandeur}, " if qui else ""
            lignes += (
                f'<li><a href="/demandes/{code}">{e(d.demarche.nom)}</a> <span class="statut">{e(d.issue(aujourdhui))}</span>'
                f"<br><small>{code}, {de}le {jour(d.evenements[0]['jour'])}{suite}</small></li>"
            )
        return f'<ul class="liste">{lignes}</ul>' if lignes else ""

    # --- Asking

    def demarche(
        self, compte: str, jeton: str, code: str, saisie=None, lignes=None, examen: Examen | None = None, message=None
    ) -> str:
        d = self.g.demarche(code).demarche
        corps = f"<h1>{e(d.nom)}</h1><p>Le groupe a {duree(d.delai)} pour répondre. {SILENCE.get(d.silence, '')}</p><p><small>{e(d.source)}.</small></p>"
        if examen:
            corps += f'<div class="lavis" role="status" id="resultat"><h2>Ce que donnent vos réponses</h2>{self._examen(examen)}<p>Rien n\'a été envoyé ni gardé. Une personne décide, et peut décider autrement.</p></div>'
        if d.champs and self.g.etat.ia and self.g.etat.ia.local:
            corps += f'<p><a href="/assistant/demarches/{e(code)}">Raconter ma situation, pour qu\'une IA de cet ordinateur propose des réponses</a></p>'
        if self.g.remplissage(compte, code):
            corps += self.formulaire(
                f"/demarches/{code}/remplir",
                jeton,
                "<p>Le groupe connaît déjà une partie des réponses.</p>",
                "Remplir avec ma fiche",
            )
        contenu = champs_html(d.champs, saisie, lignes)
        if d.droit:
            contenu += '<p><button name="simuler" value="oui">Voir ce que j\'aurais, sans rien envoyer</button></p>'
        if d.pieces:
            contenu += f"<h2>Pièces</h2><p>Vous pourrez envoyer plus tard celles qui manquent. {FICHIER_MAX // 1_000_000} Mo au plus pour un envoi.</p>"
            contenu += self._champs_pieces(d, [p.code for p in d.pieces])
        contenu += "<p>Votre demande est lue par les personnes qui instruisent, et par elles seules.</p>"
        corps += self.formulaire(f"/demarches/{code}", jeton, contenu, "Envoyer ma demande", True, True)
        return self.cadre(d.nom, corps, compte, message, "/demandes")

    @staticmethod
    def _champs_pieces(d: Demarche, codes) -> str:
        return "".join(
            f'<label for="piece-{p.code}">{e(p.nom)}{"" if p.obligatoire else " <small>(facultatif)</small>"}</label><input type="file" name="piece.{p.code}" id="piece-{p.code}">'
            for p in d.pieces
            if p.code in codes
        )

    @staticmethod
    def _examen(x: Examen | dict) -> str:
        x = x if isinstance(x, dict) else vars(x)
        corps = (
            f"<p><b>{lire_montant(x['montant'])} {e(x['unite'])}</b>, au {jour(x['jour'])}.</p>"
            if x["ouvert"]
            else "<p><b>Aucun droit.</b></p>"
        )
        for titre, contenu in (
            ("Conditions non remplies", x["manque"]),
            ("Supposé, faute de réponse", x["supposees"]),
            ("À vérifier par une personne", x["a_verifier"]),
        ):
            if contenu:
                corps += f"<p>{titre} :</p><ul>{''.join(f'<li>{e(y)}</li>' for y in contenu)}</ul>"
        etapes = "\n".join(x["explication"])
        return corps + f'<details><summary>Le calcul, étape par étape</summary><pre tabindex="0">{e(etapes)}</pre></details>'

    # --- One request

    def demande(self, compte: str, jeton: str, code: str, d: Dossier, message=None) -> str:
        aujourdhui, f = self.g.m.aujourdhui(), self.formulaire
        etat, base, sienne = d.etat(aujourdhui), f"/demandes/{code}", d.demandeur == compte
        en_cours = etat.statut in (INCOMPLET, EN_RETARD) or (etat.limite is not None and etat.depuis is None)
        corps = (
            f'<h1>{e(d.demarche.nom)}</h1><p><span class="statut">{e(d.issue(aujourdhui))}</span> '
            f"<small>{code}, {'' if sienne else 'de ' + d.demandeur + ', '}le {jour(d.evenements[0]['jour'])}</small></p>"
        )
        corps += self._ou_on_en_est(d, etat, sienne)
        if s := self.g.suivi(code, d):
            corps += self._versements(code, s, jeton, sienne)
        elif (sienne or self.g.tient_les_comptes(compte)) and self.g._guichet(code):
            corps += f'<p><a class="bouton" href="/subventions/{code}">Voir ses versements</a></p>'
        noms = {p.code: p.nom for p in d.demarche.pieces}
        manquent = [p for p in noms if p not in d._recues()]
        if en_cours and sienne and manquent:
            corps += "<h2>Envoyer des pièces</h2>" + f(
                f"{base}/pieces", jeton, self._champs_pieces(d.demarche, manquent) + "<p>", "Envoyer", True, True
            )
        if sienne and etat.statut == REFUSE and d.issue(aujourdhui) == REFUSE:
            corps += self._recours(d, jeton, base, aujourdhui)
        if not sienne:
            corps += self.lectures_demande(code, d, jeton)
            corps += self._instruction(d, jeton, base, aujourdhui, manquent if en_cours else None)
        corps += "<h2>Réponses</h2>" + valeurs_html(d.demarche.champs, d.evenements[0]["reponses"])
        if fichiers := self.g.m.pieces_de(code):
            corps += (
                '<h2>Fichiers</h2><ul class="liste">'
                + "".join(
                    f'<li><a href="{base}/fichiers/{x["numero"]}">{e(x["nom"])}</a><br><small>{e(noms[x["piece"]])}, {taille(x["taille"])}</small></li>'
                    for x in fichiers
                )
                + "</ul>"
            )
        corps += "<h2>Ce qui s'est passé</h2>" + self._recit(d, noms, aujourdhui)
        if en_cours and sienne:
            certain = (
                '<label class="choix"><input type="checkbox" name="certain" value="oui" required>Je retire ma demande</label><p>'
            )
            corps += (
                f"<details><summary>Retirer cette demande</summary>{f(f'{base}/retirer', jeton, certain, 'Retirer')}</details>"
            )
        return self.cadre(
            d.demarche.nom, corps + '<p><a href="/demandes">Toutes les demandes</a></p>', compte, message, "/demandes"
        )

    @staticmethod
    def _ou_on_en_est(d: Dossier, etat, sienne: bool) -> str:
        noms = {p.code: p.nom for p in d.demarche.pieces}
        corps = ""
        if etat.statut in (ACCORDE, REFUSE) and etat.implicite:
            corps += f"<p>Personne n'a répondu à temps : depuis le {jour(etat.depuis)}, ce silence vaut {'accord' if etat.statut == ACCORDE else 'refus'}.</p>"
        elif etat.statut == EN_RETARD:
            corps += (
                f'<p class="message">Le groupe devait répondre avant la fin du {jour(etat.limite)}. Il doit encore le faire.</p>'
            )
        elif etat.limite:
            corps += f"<p>Le groupe doit répondre avant la fin du {jour(etat.limite)}.{' ' + SILENCE[d.demarche.silence] if sienne and d.demarche.silence in SILENCE else ''}</p>"
        elif etat.statut == INCOMPLET:
            corps += "<p>Le délai de réponse repartira quand les pièces demandées seront arrivées.</p>"
        if etat.manquantes and etat.statut not in (ACCORDE, REFUSE, BROUILLON):
            corps += f"<p>Il manque : {e(', '.join(noms[x] for x in etat.manquantes))}.</p>"
        return corps

    def _recours(self, d: Dossier, jeton: str, base: str, aujourdhui: date) -> str:
        formes, lignes = {x["code"] for x in d._tous("recours")}, ""
        for r in d.demarche.recours:
            if r.code in formes:
                continue
            try:
                limite = d.recours_jusquau(r.code, aujourdhui)
            except Irregularite as x:
                lignes += f"<li>{e(r.nom)}<br><small>{e(x)}</small></li>"
                continue
            if limite and aujourdhui > limite:
                lignes += f"<li>{e(r.nom)}<br><small>le délai a pris fin le {jour(limite)}</small></li>"
                continue
            quand = f"jusqu'au {jour(limite)}" if limite else "sans limite de temps"
            contenu = (
                self.cache(recours=r.code)
                + self.champ(f"motif-{r.code}", "Ce que vous contestez, et pourquoi", lignes="petit").replace(
                    f'name="motif-{r.code}"', 'name="motif"'
                )
                + "<p>"
            )
            lignes += f"<li>{e(r.nom)}<br><small>{quand}</small><details><summary>Former ce recours</summary>{self.formulaire(f'{base}/recours', jeton, contenu, 'Envoyer ce recours')}</details></li>"
        return f'<h2>Contester</h2><ul class="liste">{lignes}</ul>' if lignes else ""

    def _instruction(self, d: Dossier, jeton: str, base: str, aujourdhui: date, manquent: list[str] | None) -> str:
        f, corps, recours = self.formulaire, "", {r.code: r.nom for r in d.demarche.recours}
        for code in self.g.recours_en_attente(d):
            x = next(x for x in d._tous("recours") if x["code"] == code)
            contenu = (
                self.cache(recours=code)
                + f"<label>Réponse{self.liste('succes', {'': 'Choisir', 'non': 'Rejeter le recours', 'oui': 'Donner raison, et annuler le refus'}).replace(' id=', ' data-id=')}</label>"
                + '<label>Pourquoi<textarea name="motif" required></textarea></label><p>'
            )
            corps += f'<div class="lavis"><h2>{e(recours[code])}</h2><div class="alinea">{paragraphes(x["motif"])}</div>{f(f"{base}/reponse", jeton, contenu, "Répondre au recours", True)}</div>'
        if manquent is None:
            return corps
        if self.g.etat.ia and self.g.etat.ia.local:
            contenu = self.champ("question", "Ce que vous voulez vérifier, facultatif", lignes="petit", requis=False) + "<p>"
            contenu += f"<p>{e(self.g.etat.ia.lieux['local'])}, lit la demande et relève les points à regarder. La personne verra qu'une IA l'a lue. Les fichiers joints ne sont pas lus.</p>"
            corps += (
                f"<details><summary>Préparer avec l'IA</summary>{f(f'/assistant{base}', jeton, contenu, 'Préparer')}</details>"
            )
        examen = None
        if d.demarche.droit:
            corps += "<h2>Ce que donne le calcul</h2>"
            try:
                examen = d.examiner()
                corps += self._examen(examen)
            except Irregularite as x:
                corps += f"<p>{e(x)}.</p>"
        faites = {x["etape"] for x in d._tous("étape")}
        if etape := next((x for x in d.demarche.etapes if x not in faites), None):
            contenu = (
                self.cache(etape=etape) + self.champ("avis", "Avis ou remarque, facultatif", lignes="petit", requis=False) + "<p>"
            )
            corps += f"<h2>Étape suivante : {e(etape)}</h2>{f(f'{base}/etape', jeton, contenu, 'Franchir cette étape', True)}"
        else:
            montant = lire_montant(examen.montant) if examen and examen.ouvert else ""
            unite = d.demarche.droit.unite if d.demarche.droit else "€"
            contenu = (
                f'<label for="sens">Réponse</label>{self.liste("sens", {"": "Choisir", "accord": "Accorder", "refus": "Refuser"})}'
                + self.champ(
                    "montant",
                    f"Montant accordé, en {unite}",
                    montant,
                    "" if d.demarche.droit else "Laissez vide si la demande ne porte pas sur une somme.",
                    requis=False,
                )
                + self.champ(
                    "motif",
                    "Pourquoi",
                    aide="À dire en cas de refus, ou si la réponse s'écarte du calcul.",
                    lignes="petit",
                    requis=False,
                )
                + "<p>La personne est prévenue aujourd'hui. La réponse ne se modifie plus ensuite.</p>"
            )
            corps += f"<h2>Répondre</h2>{f(f'{base}/decider', jeton, contenu, 'Rendre la réponse', True)}"
        if manquent:
            noms = {p.code: p.nom for p in d.demarche.pieces}
            cases = "".join(
                f'<label class="choix"><input type="checkbox" name="piece" value="{p}">{e(noms[p])}</label>' for p in manquent
            )
            contenu = (
                f"<fieldset><legend>Pièces attendues</legend>{cases}</fieldset>"
                + self.champ("limite", "À envoyer jusqu'au", str(aujourdhui + timedelta(days=30)), type_="date")
                + "<p>"
            )
            corps += (
                f"<details><summary>Demander des pièces</summary>{f(f'{base}/demander', jeton, contenu, 'Demander')}</details>"
            )
        return corps

    def _recit(self, d: Dossier, pieces: dict[str, str], aujourdhui: date) -> str:
        recours, lignes = {r.code: r.nom for r in d.demarche.recours}, ""
        for x in d.evenements:
            detail = ""
            if x.get("pieces"):
                detail = f"<p>{e(', '.join(pieces[p] for p in x['pieces']))}{', avant la fin du ' + jour(x['limite']) if 'limite' in x else ''}.</p>"
            if "code" in x:
                detail = f"<p>{e(recours[x['code']])}{'' if 'succes' not in x else ' : refus annulé' if x['succes'] else ' : rejeté'}.</p>"
            if "etape" in x:
                detail = f"<p>{e(x['etape'])}</p>{paragraphes(x['avis'])}"
            if "sens" in x:
                unite = d.demarche.droit.unite if d.demarche.droit else "€"
                montant = f" : {lire_montant(x['montant'])} {e(unite)}" if x.get("montant") else ""
                detail = f"<p><b>{'Accordée' if x['sens'] == ACCORD else 'Refusée'}{montant}</b>, par {x['auteur']}.</p>"
                if x.get("ecart"):
                    detail += "<p>Cette réponse s'écarte du calcul, ou s'en passe.</p>"
                if x.get("examen"):
                    detail += (
                        f"<details><summary>Le calcul gardé avec cette réponse</summary>{self._examen(x['examen'])}</details>"
                    )
            lignes += f"<li><b>{NOMS[x['genre']]}</b>, le {jour(x['jour'])}{detail}{paragraphes(x.get('motif', ''))}</li>"
        for r in d.demarche.recours:  # an appeal nobody answered in time
            repondu = any(x["code"] == r.code for x in d._tous("réponse au recours"))
            if not repondu and (x := d._reponse(r.code, aujourdhui)):
                lignes += f"<li><b>Recours rejeté par le silence</b>, le {jour(x['jour'])}<p>{e(r.nom)}.</p></li>"
        return f'<ol class="liste">{lignes}</ol>'
