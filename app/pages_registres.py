"""The pages of the registers."""

from datetime import date, timedelta

from app.html import duree, e, jour
from app.saisie import champs_html, en_clair, valeurs_html
from modules.registres.registres import A_VENIR, ACTIVE, CLOSE, Lien, Registres


class PagesRegistres:
    def registres(self, compte: str) -> str:
        r, aujourdhui = self.g.registres(compte), self.g.m.aujourdhui()
        corps = "<h1>Registres</h1><p>Seules les personnes qui tiennent les registres les voient. Ouvrir la fiche d'une personne laisse une trace.</p>"
        if a_effacer := r.a_effacer(aujourdhui):
            corps += "<h2>À effacer</h2><p>Leur durée de conservation est passée.</p>" + self._fiches(r, a_effacer)
        corps += '<h2>Tous les registres</h2><ul class="liste">'
        for code, x in r.regles.registres.items():
            n = len(r.fiches(code, aujourdhui))
            corps += f'<li><a href="/registres/{e(code)}">{e(x.nom)}</a><br><small>{n} fiche{"s" if n > 1 else ""}</small></li>'
        corps += f"</ul><p><small>{e(r.regles.nom)}. {e(r.regles.source)}.</small></p>"
        return self.cadre("Registres", corps, compte, ici="/registres")

    def _fiches(self, r: Registres, fiches: list[str]) -> str:
        lignes = "".join(f'<li><a href="/fiches/{f}">{e(self.g.nom_fiche(r, f))}</a></li>' for f in fiches)
        return f'<ul class="liste">{lignes}</ul>' if lignes else "<p>Aucune fiche.</p>"

    def registre(self, compte: str, code: str, recherche: str) -> str:
        r = self.g.registres(compte)
        type_ = r.regles.registres[code]
        corps = (
            f"<h1>{e(type_.nom)}</h1>"
            f'<form method="get" role="search" class="rangee"><input type="text" name="q" value="{e(recherche)}" aria-label="Chercher dans ce registre" placeholder="Chercher dans ce registre"><button>Chercher</button></form>'
            f'<div class="rangee"><a class="bouton fort" href="/registres/{e(code)}/nouvelle">Ajouter une fiche</a></div>'
            + self._fiches(r, self.g.fiches_de(r, code, recherche))
        )
        if closes := self.g.fiches_de(r, code, closes=True):
            corps += f"<details><summary>Fiches closes</summary>{self._fiches(r, closes)}</details>"
        if type_.conservation:
            corps += f"<p><small>Une fiche close se garde {duree(type_.conservation)}, puis elle est à effacer.</small></p>"
        return self.cadre(type_.nom, corps + '<p><a href="/registres">Tous les registres</a></p>', compte, ici="/registres")

    def nouvelle_fiche(self, compte: str, jeton: str, code: str, saisie=None, proches=(), message=None) -> str:
        r = self.g.registres(compte)
        type_, aujourdhui = r.regles.registres[code], self.g.m.aujourdhui()
        avant = ""
        if proches:
            avant = (
                f'<div class="lavis"><h2>Peut-être déjà inscrit</h2>{self._fiches(r, proches)}'
                '<label class="choix"><input type="checkbox" name="distincte" value="oui">Ce n\'est pas la même fiche, l\'ajouter quand même</label></div>'
            )
        depuis = f'<label for="depuis">Vrai depuis le</label><input type="date" name="depuis" id="depuis" value="{aujourdhui}">'
        corps = f"<h1>Ajouter une fiche</h1><p>Registre : {e(type_.nom)}.</p>" + self.formulaire(
            f"/registres/{code}", jeton, avant + champs_html(type_.champs, saisie) + depuis + "<p>", "Ajouter", True
        )
        return self.cadre("Ajouter une fiche", corps, compte, message)

    def fiche(
        self,
        compte: str,
        jeton: str,
        r: Registres,
        fiche: str,
        au: date | None = None,
        su: date | None = None,
        saisie=None,
        message=None,
    ) -> str:
        g, f, aujourdhui = self.g, self.formulaire, self.g.m.aujourdhui()
        type_, etat, base = g.type_fiche(fiche), r.etat(fiche, aujourdhui), f"/fiches/{fiche}"
        debut, fin = r._bornes(fiche)
        corps = f'<h1>{e(g.nom_fiche(r, fiche))}</h1><p><span class="statut">{etat}</span> <small>{e(type_.nom)}, depuis le {jour(debut)}{f", close le {jour(fin)}" if fin else ""}</small></p>'
        passe = au is not None or su is not None
        # A closed record is read as it was on its last day, and one to come on its first.
        vu = au or (
            fin - timedelta(days=1) if etat == CLOSE and fin > debut else debut if etat in (CLOSE, A_VENIR) else aujourdhui
        )
        if passe:
            corps += f'<p class="message bon">Au {jour(vu)}{f", telle qu’on la connaissait le {jour(su)}" if su else ""}. <a href="{base}">Revenir à aujourd’hui</a></p>'
        corps += valeurs_html(type_.champs, r.lire(fiche, vu, su))
        liens = r.liens(fiche, vu, su_le=su)
        lignes = "".join(self._lien(r, fiche, x, jeton, etat == ACTIVE and not passe) for x in liens)
        corps += f'<h2>Liens</h2><ul class="liste">{lignes}</ul>' if lignes else "<h2>Liens</h2><p>Aucun lien.</p>"
        if etat == ACTIVE and not passe:
            corps += self._relier(r, jeton, fiche) + self._modifier(
                jeton, base, type_, r.lire(fiche, aujourdhui), saisie, aujourdhui
            )
        corps += self._passe(r, fiche, type_, base, vu, su)
        if not passe:
            corps += self._fin(r, jeton, fiche, type_, etat, base, aujourdhui, f)
        code = fiche.rpartition("-")[0]
        return self.cadre(
            "Fiche", corps + f'<p><a href="/registres/{code}">Retour au registre</a></p>', compte, message, "/registres"
        )

    def _lien(self, r: Registres, fiche: str, x: Lien, jeton: str, modifiable: bool) -> str:
        regle = r.regles.liens[x.type]
        autre = x.vers if x.de == fiche else x.de
        nom = f'<a href="/fiches/{autre}">{e(self.g.nom_fiche(r, autre))}</a>'
        phrase = f"{e(regle.nom[:1].upper() + regle.nom[1:])} {nom}" if x.de == fiche else f"{nom} {e(regle.nom)} cette fiche"
        plus = "".join(f", {e(c.nom.lower())} : {e(en_clair(c, x.valeurs[c.code]))}" for c in regle.champs if c.code in x.valeurs)
        fin = ""
        if modifiable:
            contenu = self.cache(lien=x.code) + self._le_et_motif("Premier jour sans ce lien", self.g.m.aujourdhui())
            fin = f"<details><summary>Mettre fin à ce lien</summary>{self.formulaire(f'/fiches/{fiche}/delier', jeton, contenu, 'Mettre fin')}</details>"
        return f"<li>{phrase}{plus}<br><small>depuis le {jour(x.depuis)}</small>{fin}</li>"

    @staticmethod
    def _le_et_motif(titre: str, le: date) -> str:
        return f'<label>{titre}<input type="date" name="le" value="{le}"></label><label>Pourquoi<input type="text" name="motif" required></label><p>'

    def _relier(self, r: Registres, jeton: str, fiche: str) -> str:
        corps, type_ = "", fiche.rpartition("-")[0]
        for code, regle in r.regles.liens.items():
            cibles = {k: v for k, v in self.g.cibles(r, code).items() if k != fiche} if type_ in regle.de else {}
            if not cibles:
                continue
            liste = self.liste("vers", cibles).replace(' id="vers"', "")
            contenu = (
                self.cache(type=code)
                + f"<label>{e(regle.nom[:1].upper() + regle.nom[1:])}{liste}</label>"
                + champs_html(regle.champs, prefixe=f"{code}.")
                + f'<label>Depuis le<input type="date" name="le" value="{self.g.m.aujourdhui()}"></label><p>'
            )
            corps += f"<details><summary>Ajouter un lien : {e(regle.nom)}</summary>{self.formulaire(f'/fiches/{fiche}/lier', jeton, contenu, 'Ajouter ce lien')}</details>"
        return corps

    def _modifier(self, jeton: str, base: str, type_, valeurs: dict, saisie, aujourdhui: date) -> str:
        contenu = champs_html(type_.champs, saisie or valeurs) + self._le_et_motif("Vrai depuis le", aujourdhui)
        return (
            f"<h2>Modifier</h2><details{' open' if saisie else ''}><summary>Changer ou corriger cette fiche</summary>"
            "<p>Pour corriger une erreur, donnez le jour où la mauvaise valeur a commencé. L'ancienne reste dans l'historique.</p>"
            f"{self.formulaire(f'{base}/changer', jeton, contenu, 'Enregistrer')}</details>"
        )

    def _passe(self, r: Registres, fiche: str, type_, base: str, vu: date, su: date | None) -> str:
        noms = {c.code: c for c in type_.champs}
        lignes, avant = "", {}
        for depuis, valeurs in r.historique(fiche):
            change = [
                f"{noms[k].nom} : {en_clair(noms[k], valeurs[k]) if k in valeurs else 'retiré'}"
                for k in noms
                if valeurs.get(k) != avant.get(k)
            ]
            lignes += f'<tr><th scope="row">{jour(depuis)}</th><td>{e(", ".join(change) or "Sans changement")}</td></tr>'
            avant = valeurs
        return (
            '<details><summary>Historique</summary><div class="defile"><table class="mots"><tr><th scope="col">Vrai depuis</th><th scope="col">Ce qui change</th></tr>'
            f'{lignes}</table></div><form method="get" action="{base}"><label>Voir la fiche au<input type="date" name="au" value="{vu}"></label>'
            f'<label>Telle qu\'on la connaissait le, facultatif<input type="date" name="su" value="{su or ""}"></label><p><button>Voir</button></p></form></details>'
        )

    def _fin(self, r: Registres, jeton: str, fiche: str, type_, etat: str, base: str, aujourdhui: date, f) -> str:
        if etat != CLOSE and r._bornes(fiche)[1] is None:
            contenu = self._le_et_motif("Premier jour où elle ne vaut plus", aujourdhui)
            return f"<details><summary>Clore cette fiche</summary><p>Elle reste lisible, et ses liens prennent fin.</p>{f(f'{base}/clore', jeton, contenu, 'Clore')}</details>"
        limite = r._effacable_le(fiche)
        texte = "Elle ne pourra plus être lue. Le journal garde la preuve qu'une fiche a existé, sans rien de ce qu'elle disait."
        certain = '<label class="choix"><input type="checkbox" name="certain" value="oui" required>J\'efface cette fiche pour toujours</label>'
        if limite is None or aujourdhui < limite:
            texte += (
                f" Elle se garde jusqu'au {jour(limite - timedelta(days=1))}, sauf si la personne demande son effacement."
                if limite
                else ""
            )
            certain += '<label class="choix"><input type="checkbox" name="demande" value="oui" required>La personne le demande, ou la fiche est une erreur</label>'
        return f"<h2>Effacer</h2><p>{texte}</p>{f(f'{base}/effacer', jeton, certain + '<p>', 'Effacer')}"
