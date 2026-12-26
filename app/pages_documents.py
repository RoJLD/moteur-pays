"""The pages of documents, and of the search."""

from app.documents import FICHIER_MAX, Document
from app.html import e, jour, nombre
from modules.documents.conservation import SORTS


def taille(n: int) -> str:
    return f"{n} octets" if n < 1000 else f"{nombre(n / 1000, 0, False)} ko" if n < 1e6 else f"{nombre(n / 1e6, 1, False)} Mo"


class PagesDocuments:
    @staticmethod
    def recherche_champ(requete: str = "") -> str:
        return (
            '<form method="get" action="/recherche" role="search" class="rangee"><input type="text" name="q" '
            f'value="{e(requete)}" aria-label="Chercher dans tout ce que le groupe a écrit" placeholder="Chercher dans tout ce que le groupe a écrit" required><button>Chercher</button></form>'
        )

    def recherche(self, compte: str, requete: str) -> str:
        trouves = self.g.chercher(compte, requete)
        corps = "<h1>Recherche</h1>" + self.recherche_champ(requete)
        lignes = "".join(
            f'<li><a href="{t.fiche.lien}">{e(t.fiche.titre)}</a> <span class="statut">{t.fiche.genre}</span>'
            f"<br><small>{e(t.avant)}<b>{e(t.mot)}</b>{e(t.apres)}</small></li>"
            for t in trouves
        )
        corps += (
            f'<ul class="liste">{lignes}</ul>' if lignes else "<p>Rien ne contient tous ces mots.</p>" if requete.strip() else ""
        )
        return self.cadre("Recherche", corps, compte)

    def _echeance(self, d: Document) -> str:
        etat = self.g.etat
        serie, fin = etat.serie(d), etat.echeance(d)
        if d.elimine:
            return f"éliminé le {jour(d.elimine)}"
        if d.gel:
            return "gelé"
        if serie.duree is None:
            return SORTS[serie.sort]
        if fin is None:
            return f"en attente de sa date : {serie.depart.lower()}"
        passe = fin < self.g.m.aujourdhui()
        return SORTS[serie.sort] if passe else f"à garder jusqu'au {jour(fin)}"

    def documents(self, compte: str, jeton: str, saisie=None, message=None) -> str:
        etat, s = self.g.etat, saisie or {}
        corps = "<h1>Documents</h1>" + self.recherche_champ()
        siens = self.g.documents_de(compte)
        archiviste = self.g.peut(compte, "archiver")
        a_traiter = [d for d in siens if self.g.eliminable(d)] if archiviste else []
        for titre, liste in (("Délai passé, à traiter", a_traiter), ("Tous les documents", siens)):
            if titre.startswith("Délai") and not liste:
                continue
            lignes = "".join(
                f'<li><a href="/documents/{d.code}">{e(d.titre)}</a> <span class="statut">{e(self._echeance(d))}</span>'
                f"<br><small>{e(etat.serie(d).nom)}{', réservé' if etat.serie(d).reserve else ''}, versé le {jour(d.jour)}</small></li>"
                for d in reversed(liste)
            )
            corps += f"<h2>{titre}</h2>" + (
                f'<ul class="liste">{lignes}</ul>' if lignes else "<p>Aucun document pour l'instant.</p>"
            )
        if archiviste:
            series = {k: x.nom + (", réservé" if x.reserve else "") for k, x in etat.conservation.series.items()}
            contenu = (
                '<label for="fichier">Fichier</label><input type="file" name="fichier" id="fichier" required>'
                f"<small>{FICHIER_MAX // 1_000_000} Mo au plus.</small>"
                + self.champ(
                    "titre",
                    "Titre",
                    s.get("titre", ""),
                    "Il reste au registre même après l'élimination : n'y mettez aucun nom de personne.",
                )
                + f'<label for="serie">Genre de document</label>{self.liste("serie", series, s.get("serie"))}'
                + self.champ(
                    "depart",
                    "Début du délai",
                    s.get("depart", ""),
                    "Voir le tableau ci-dessous. Laissez vide si ce jour n'est pas encore venu.",
                    type_="date",
                    requis=False,
                )
            )
            corps += f'<div class="lavis"><h2>Verser un document</h2>{self.formulaire("/documents", jeton, contenu + "<p>", "Verser", True, fichier=True)}</div>'
        verifier = '<label for="copie">Fichier à vérifier</label><input type="file" name="fichier" id="copie" required><p>'
        corps += (
            "<h2>Vérifier une copie</h2><p>L'app dit si un fichier est, au caractère près, un document versé ici, même éliminé depuis. Elle ne garde pas ce fichier.</p>"
            + self.formulaire("/documents/verifier", jeton, verifier, "Vérifier", fichier=True)
        )
        lignes = "".join(
            f"<tr><td>{e(x.nom)}</td><td>{e(x.depart)}</td><td>{self._duree(x)}</td><td>{e(x.source)}</td></tr>"
            for x in etat.conservation.series.values()
        )
        corps += (
            f'<h2>Combien de temps</h2><div class="defile"><table class="mots"><tr><th>Document</th><th>Début du délai</th><th>Durée</th><th>Source</th></tr>{lignes}</table></div>'
            f"<p><small>{e(etat.conservation.nom)}. {e(etat.conservation.source)}.</small></p>"
        )
        return self.cadre("Documents", corps, compte, message, "/documents")

    @staticmethod
    def _duree(serie) -> str:
        if serie.duree is None:
            return "Toujours"
        mois = serie.duree.mois
        duree = (
            f"{mois // 12} ans"
            if mois and mois % 12 == 0 and mois > 12
            else f"{mois} mois"
            if mois
            else f"{serie.duree.jours} jours"
        )
        return f"{duree}, puis {SORTS[serie.sort]}"

    def verification(self, compte: str, contenu: bytes, nom: str) -> str:
        trouves = self.g.reconnaitre(compte, contenu)
        corps = f"<h1>Vérifier une copie</h1><p>Fichier : {e(nom)}</p>"
        if trouves:
            corps += '<p class="message bon">Ce fichier est identique, au caractère près, à :</p><ul class="liste">' + "".join(
                f'<li><a href="/documents/{d.code}">{e(d.titre)}</a><br><small>Versé par {d.auteur} le {jour(d.jour)}</small></li>'
                for d in trouves
            )
            corps += "</ul>"
        else:
            corps += "<p class=\"message\">Ce fichier n'est aucun des documents que vous pouvez voir ici. Un seul caractère changé suffit, et rouvrir un fichier puis l'enregistrer peut le changer.</p>"
        return self.cadre("Vérifier une copie", corps + '<p><a href="/documents">Revenir aux documents</a></p>', compte)

    def document(self, compte: str, jeton: str, d: Document, message=None) -> str:
        etat, base, f = self.g.etat, f"/documents/{d.code}", self.formulaire
        serie = etat.serie(d)
        depart = f"{serie.depart} : {jour(d.depart)}" if d.depart else f"{serie.depart} : pas encore"
        corps = (
            f"<h1>{e(d.titre)}</h1><p><span class=statut>{e(self._echeance(d)[:1].upper() + self._echeance(d)[1:])}</span> "
            f"<small>Versé par {d.auteur} le {jour(d.jour)}</small></p>"
            f"<p>{e(serie.nom)}{', réservé aux personnes qui tiennent les archives' if serie.reserve else ''}.<br>{e(depart)}. {self._duree(serie)}.<br>{e(d.fichier)}, {taille(d.taille)}</p>"
        )
        if d.gel:
            corps += f'<div class="avis"><b>Gelé, ne peut pas être éliminé</b> : {e(d.gel)}</div>'
        boutons = "" if d.elimine else f'<a class="bouton fort" href="{base}/fichier">Télécharger</a>'
        corps += (
            f'<div class="rangee">{boutons}<a class="bouton" href="{base}/preuve.json">Télécharger la preuve de dépôt</a></div>'
        )
        corps += f"<p><small>Empreinte du fichier : <code>{d.empreinte}</code></small></p>"
        if d.elimine or not self.g.peut(compte, "archiver"):
            return self.cadre(d.titre, corps, compte, message)
        if d.depart is None:
            contenu = self.champ("depart", serie.depart, type_="date")
            corps += "<h2>Début du délai</h2>" + f(f"{base}/dater", jeton, contenu + "<p>", "Noter cette date")
        if d.gel:
            corps += f'<div class="rangee">{f(f"{base}/geler", jeton, "", "Lever le gel")}</div>'
        else:
            contenu = self.champ("motif", "Pourquoi il faut le garder, un litige par exemple", lignes="petit")
            corps += (
                f"<details><summary>Geler ce document</summary>{f(f'{base}/geler', jeton, contenu + '<p>', 'Geler')}</details>"
            )
        if self.g.eliminable(d):
            certain = '<label class="choix"><input type="checkbox" name="certain" value="oui" required>Je détruis ce fichier pour toujours</label>'
            corps += "<h2>Éliminer</h2><p>Il restera son titre, son empreinte, et qui l'a éliminé.</p>" + f(
                f"{base}/eliminer", jeton, certain, "Éliminer"
            )
        return self.cadre(d.titre, corps, compte, message)
