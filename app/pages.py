"""The pages, as plain HTML with forms. Whatever people wrote goes through `e`, and identifiers become names at the very end."""

import json
import re
from datetime import date
from decimal import Decimal

from app.gestes import PagesGestes
from app.groupe import ADOPTEE, DEBAT, INSCRITE, Depot, Groupe, Proposition, Vive, choix_de_regles
from app.html import ANONYME, e, jour, md, nombre, nommer, paragraphes, pluriel
from app.pages_achats import PagesAchats
from app.pages_assistants import PagesAssistants
from app.pages_association import PagesAssociation
from app.pages_boite import PagesBoite
from app.pages_calculs import PagesCalculs
from app.pages_commune import PagesCommune
from app.pages_comptes import PagesComptes
from app.pages_demandes import PagesDemandes
from app.pages_documents import PagesDocuments
from app.pages_donnees import PagesDonnees
from app.pages_dotations import PagesDotations
from app.pages_echanges import PagesEchanges
from app.pages_impots import PagesImpots
from app.pages_institution import PagesInstitution
from app.pages_participation import PagesParticipation
from app.pages_personnel import PagesPersonnel
from app.pages_registres import PagesRegistres
from app.pages_urbanisme import PagesUrbanisme
from app.pages_versements import PagesVersements
from modules.deliberation.assemblees import rediger
from modules.deliberation.fabrique import PARAMETRES, Changement, ecrire
from modules.deliberation.textes import (
    INSERER,
    INSERER_ARTICLE,
    SUPPRIMER,
    SUPPRIMER_ARTICLE,
    Texte,
    appliquer,
    comparer,
    souligner,
)
from modules.droits.mandats import DROITS, ORGANISER, PERSONNELS

SAUTS = {1: "Demain", 16: "Dans seize jours", 366: "Dans un an"}  # in the trial only
AIDE_TEXTE = "Séparez les paragraphes par une ligne vide. Pour plusieurs articles, écrivez « ## Article 1 » seul sur sa ligne."


class Pages(
    PagesImpots,
    PagesPersonnel,
    PagesAchats,
    PagesAssistants,
    PagesAssociation,
    PagesBoite,
    PagesCalculs,
    PagesDotations,
    PagesCommune,
    PagesComptes,
    PagesDemandes,
    PagesDocuments,
    PagesDonnees,
    PagesEchanges,
    PagesGestes,
    PagesInstitution,
    PagesParticipation,
    PagesRegistres,
    PagesUrbanisme,
    PagesVersements,
):
    def __init__(self, groupe: Groupe, essai: dict[str, str] | None = None):
        self.g = groupe
        super().__init__()
        self.essai = essai or {}  # invented people one can enter as, in the trial only

    def cadre(
        self, titre: str, corps: str, compte: str | None = None, message: tuple[str, str] | None = None, ici: str = ""
    ) -> str:
        nom, liens = self.g.etat.nom or "Nouveau groupe", []
        if self.g.peut(compte, "lire"):
            liens = [("/", "Propositions"), ("/seances", "Séances"), ("/journal", "Journal"), ("/membres", "Membres")]
            if self.g.etat.participation:
                liens.insert(2, ("/participation", "Participation"))
            if self.g.etat.conservation:
                liens.insert(-2, ("/documents", "Documents"))
            if self.g.etat.statuts:
                liens.insert(-2, ("/association", self.g.sorte().capitalize()))
            elif self.g.peut_composer(compte):
                liens.insert(-2, ("/institution", "Institution"))
            if self.g.etat.regles_comptables:
                liens.insert(-2, ("/comptes", "Comptes"))
            if self.g.achats_prevus():
                liens.insert(-2, ("/achats", "Achats"))
            if self.g.etat.paies and (self.g.tient_le_personnel(compte) or self.g.mes_contrats(compte)):
                liens.insert(-2, ("/personnel", "Personnel"))
            if self.g.etat.regles_biens:
                liens.insert(-2, ("/biens", "Biens"))
            if self.g.etat.impots:
                liens.insert(-2, ("/impots", "Impôts"))
            if self.g.etat.mairie:
                liens.insert(-2, ("/commune", "Mairie"))
            if self.g.demandes_prevues():
                liens.insert(-2, ("/demandes", "Demandes"))
            liens.insert(-2, ("/calculs", "Calculs"))
            if self.g.sante:
                liens.insert(-2, ("/sante", "Santé"))
            if self.g.etat.regles_registres and self.g.peut(compte, "tenir"):
                liens.insert(-2, ("/registres", "Registres"))
            if self.g.etat.ia:
                liens.insert(-2, ("/assistant", "Assistant"))
            n = self.nombre_boite(compte)
            liens.append(("/boite", f"Ma boîte ({n})" if n else "Ma boîte"))
        elif self.g.etat.nom:
            liens = [("/journal", "Journal")]
        if self.g.etat.nom:
            liens.append(("/moi", compte) if compte else ("/entree", "Entrer"))
        menu = "".join(f'<a href="{u}"{" aria-current=page" if u == ici else ""}>{e(t)}</a>' for u, t in liens)
        avis = f'<p class="message {message[0]}" role="status">{e(message[1])}</p>' if message else ""
        essai = (
            "<p class=\"message\">Essai : ce groupe est inventé, et tout s'efface à l'arrêt. <a href='/entree'>Changer de personne ou de jour</a></p>"
            if self.essai
            else ""
        )
        if (compte or "").startswith("o_"):
            essai += f'<p class="message bon">Vous agissez au nom de {compte}. <a href="/moi">Changer</a></p>'
        pied = '<a href="/vie-privee">Vie privée</a> <a href="/accessibilite">Accessibilité</a>' if self.g.etat.nom else ""
        page = (
            '<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{e(titre)} · {e(nom)}</title><link rel="stylesheet" href="/style.css"><script src="/app.js" defer></script></head>'
            f'<body data-groupe="{e(nom)}"><a class="saut" href="#contenu">Aller au contenu</a><header class="haut"><b>{e(nom)}</b><nav aria-label="Menu">{menu}</nav></header><main id="contenu" tabindex="-1">{essai}{avis}{corps}</main><footer class="bas">{pied}</footer></body></html>'
        )
        return nommer(page, self.g.m.noms())

    # --- Small pieces

    @staticmethod
    def _hausser(page: str) -> str:
        """A text shown as a page of its own: its title is the page's, and its parts come right under."""
        for avant, apres in (("h2", "h1"), ("h3", "h2")):
            page = page.replace(f"<{avant}>", f"<{apres}>").replace(f"</{avant}>", f"</{apres}>")
        return page

    @staticmethod
    def formulaire(action: str, jeton: str, contenu: str, bouton: str = "", fort: bool = False, fichier: bool = False) -> str:
        genre = ' enctype="multipart/form-data"' if fichier else ""
        envoi = f"<button{' class=fort' if fort else ''}>{e(bouton)}</button>" if bouton else ""
        return f'<form method="post" action="{e(action)}"{genre}><input type="hidden" name="jeton" value="{e(jeton)}">{contenu}{envoi}</form>'

    @staticmethod
    def cache(**valeurs: str) -> str:
        return "".join(f'<input type="hidden" name="{k}" value="{e(v)}">' for k, v in valeurs.items())

    @staticmethod
    def liste(nom: str, choix: dict[str, str], actuel: str | None = None) -> str:
        options = "".join(f'<option value="{e(k)}"{" selected" if k == actuel else ""}>{e(v)}</option>' for k, v in choix.items())
        return f'<select name="{nom}" id="{nom}">{options}</select>'

    @staticmethod
    def champ(
        nom: str, titre: str, valeur: str = "", aide: str = "", lignes: str = "", type_: str = "text", requis: bool = True
    ) -> str:
        aide = f"<small>{e(aide)}</small>" if aide else ""
        requis_ = " required" if requis else ""
        if lignes:
            saisie = f'<textarea name="{nom}" id="{nom}" class="{lignes}"{requis_}>\n{e(valeur)}</textarea>'
        else:
            saisie = f'<input type="{type_}" name="{nom}" id="{nom}" value="{e(valeur)}"{requis_}>'
        return f'<label for="{nom}">{e(titre)}</label>{saisie}{aide}'

    # --- Coming in

    def fonder(self) -> str:
        defauts = {
            "assemblee": "exemple-groupe",
            "vote": "exemple-majorite-simple",
            "actes": "exemple-association",
            "participation": "exemple-groupe",
            "conservation": "exemple-groupe",
            "vie_privee": "exemple-groupe",
            "registres": "exemple-petite-institution",
            "comptabilite": "fr-association",
            "achats": "exemple-association",
            "subventions": "exemple-groupe",
            "association": "",
        }
        titres = {
            "assemblee": "Comment se tient une séance", "vote": "Ce qu'il faut pour adopter un texte",
            "actes": "Comment une décision est publiée", "droits": "Qui a le droit de faire quoi",
            "participation": "Pétitions, consultations et budgets participatifs",
            "conservation": "Combien de temps garder les documents",
            "vie_privee": "Combien de temps garder ce qui concerne les personnes",
            "registres": "Ce que contiennent les registres",
            "comptabilite": "Comment se tiennent les comptes",
            "achats": "Comment le groupe achète",
            "subventions": "Comment il verse des subventions",
            "association": "Si le groupe est une association, ses statuts",
        }  # fmt: skip
        choix = choix_de_regles()
        for g, rien in (
            ("achats", "Rien n'est prévu"),
            ("subventions", "Il n'en verse pas"),
            ("association", "Ce n'est pas une association"),
        ):
            choix[g] = {"": rien} | choix[g]
        regles = "".join(f'<label for="{g}">{e(t)}</label>{self.liste(g, choix[g], defauts.get(g))}' for g, t in titres.items())
        corps = (
            "<h1>Créer le groupe</h1><p>Vous en serez la première personne. Vous pourrez ensuite inviter les autres et leur donner des rôles.</p>"
            '<p class="message" id="message-cle" role="alert" hidden></p><form data-cle action="/fonder"><input type="hidden" name="lien">'
            + self.champ("groupe", "Nom du groupe")
            + self.champ("nom", "Votre nom, tel que le groupe le verra")
            + regles
            + "<p><small>Ces règles sont copiées dans le groupe. Elles ne changent plus ensuite.</small></p>"
            "<button class=fort>Créer le groupe avec ma clé d'accès</button></form>"
        )
        return self.cadre("Créer le groupe", corps)

    def invitation(self) -> str:
        corps = (
            "<h1>Rejoindre le groupe</h1><p>Votre appareil va créer une clé d'accès, protégée par votre empreinte, votre visage ou votre code. "
            'Ni mot de passe, ni adresse e-mail.</p><p>Avant d\'entrer, vous pouvez lire <a href="/vie-privee">ce que le groupe gardera sur vous</a>.</p><p class="message" id="message-cle" role="alert" hidden></p>'
            '<form data-cle action="/invitation"><input type="hidden" name="lien">'
            + self.champ("nom", "Votre nom, tel que le groupe le verra")
            + "<p><button class=fort>Rejoindre avec ma clé d'accès</button></p></form>"
        )
        return self.cadre("Rejoindre le groupe", corps)

    def retour(self) -> str:
        corps = (
            "<h1>Retrouver votre compte</h1><p>Ce lien ajoute une nouvelle clé d'accès à votre compte. Vos anciennes clés cessent de marcher.</p>"
            '<p class="message" id="message-cle" role="alert" hidden></p><form data-cle action="/retour"><input type="hidden" name="lien">'
            "<button class=fort>Créer ma nouvelle clé</button></form>"
        )
        return self.cadre("Retrouver votre compte", corps)

    def entree(self) -> str:
        corps = (
            '<h1>Entrer</h1><p>Utilisez la clé d\'accès créée avec votre invitation.</p><p class="message" id="message-cle" role="alert" hidden></p>'
            '<p><button class=fort id="entrer">Entrer avec ma clé d\'accès</button></p>'
            "<p><small>Clé perdue ? Demandez un lien de retour à une personne qui organise le groupe.</small></p>"
        )
        if self.essai:
            boutons = "".join(
                self.formulaire("/essai", "", self.cache(compte=c), f"{n}, {r}") for c, (n, r) in self.essai.items()
            )
            corps = f'<h1>Entrer</h1><p>Choisissez qui vous êtes. Ouvrez une fenêtre privée pour être deux personnes à la fois.</p><div class="rangee">{boutons}</div>'
            sauts = "".join(self.formulaire("/essai/avancer", "", self.cache(jours=str(n)), t) for n, t in SAUTS.items())
            corps += f'<h2>Avancer dans le temps</h2><p>Dans cet essai, nous sommes le {jour(self.g.m.aujourdhui())}. Avancer permet de tenir une assemblée ou de finir une année. On ne revient pas en arrière.</p><div class="rangee">{sauts}</div>'
        return self.cadre("Entrer", corps)

    # --- Proposals

    def accueil(self, compte: str) -> str:
        titres = {INSCRITE: "À l'ordre du jour", DEBAT: "En débat", ADOPTEE: "Adoptées, à signer"}
        corps = "<h1>Propositions</h1>"
        if self.g.peut(compte, "proposer"):
            corps += '<div class="rangee"><a class="bouton fort" href="/propositions/nouvelle">Déposer une proposition</a></div>'
        groupes = self.g.regroupes()
        for statut, propositions in groupes.items():
            corps += f'<h2>{e(titres.get(statut, statut.capitalize() + "s"))}</h2><ul class="liste">'
            for p in propositions:
                details = [f"par {p.auteur}, le {jour(p.jour)}"]
                details += pluriel(len(p.en_lice()), "amendement")
                details += pluriel(len(p.arguments), "argument")
                details += ["chiffrée"] if p.chiffrage else []
                corps += (
                    f'<li><a href="/propositions/{p.code}">{e(p.texte.titre)}</a><br><small>{e(", ".join(details))}</small></li>'
                )
            corps += "</ul>"
        if not groupes:
            corps += "<p>Aucune proposition pour l'instant.</p>"
        return self.cadre("Propositions", corps, compte, ici="/")

    def _chiffrage(self) -> str:
        return (
            "<details><summary>Joindre un chiffrage</summary><p>Composez la réforme dans le "
            '<a href="/simulateur" target="_blank" rel="noopener">simulateur</a>, puis copiez son fichier et collez-le ici.</p>'
            + self.champ("reforme", "Fichier de la réforme", lignes="code", requis=False)
            + "</details>"
        )

    def nouvelle_proposition(self, compte: str, jeton: str, saisie: dict | None = None, message=None) -> str:
        s = saisie or {}
        contenu = (
            self.cache(origine=s.get("origine", ""))
            + self.champ("titre", "Titre", s.get("titre", ""))
            + self.champ("corps", "Texte soumis au vote", s.get("corps", ""), AIDE_TEXTE, "grand")
            + self.champ("expose", "Pourquoi, en quelques phrases", s.get("expose", ""), lignes="petit", requis=False)
            + self._chiffrage().replace('class="code">\n', f'class="code">\n{e(s.get("reforme", ""))}')
        )
        corps = "<h1>Déposer une proposition</h1>" + self.formulaire("/propositions", jeton, contenu + "<p>", "Déposer", True)
        return self.cadre("Déposer une proposition", corps, compte, message)

    def amender(self, compte: str, jeton: str, p: Proposition, saisie: dict | None = None, message=None) -> str:
        s = saisie or {}
        texte = p.texte.en_markdown().split("\n\n", 1)[1].strip()
        contenu = (
            self.champ(
                "corps",
                "Le texte tel que vous le voulez",
                s.get("corps", texte),
                "Changez-le directement : l'app trouve les différences. " + AIDE_TEXTE,
                "grand",
            )
            + self.champ("expose", "Pourquoi, en quelques phrases", s.get("expose", ""), lignes="petit", requis=False)
            + self._chiffrage().replace('class="code">\n', f'class="code">\n{e(s.get("reforme", ""))}')
        )
        corps = f"<h1>Amender « {e(p.texte.titre)} »</h1>" + self.formulaire(
            f"/propositions/{p.code}/amender", jeton, contenu + "<p>", "Déposer l'amendement", True
        )
        return self.cadre("Amender", corps, compte, message)

    @staticmethod
    def differences(avant: Texte, apres: Texte) -> str:
        lignes = []
        for c in comparer(avant, apres):
            ou = f"Article {c.article}" + (
                (", après l'alinéa " if c.type == INSERER else ", alinéa ") + str(c.alinea)
                if c.alinea
                else ", au début"
                if c.type == INSERER
                else ""
            )
            ou += {SUPPRIMER: ", supprimé", SUPPRIMER_ARTICLE: ", supprimé", INSERER_ARTICLE: ", ajouté"}.get(c.type, "")
            marque = e(souligner(" ".join(c.avant), " ".join(c.apres)))
            marque = re.sub(r"~~(.+?)~~", r"<del>\1</del>", re.sub(r"\*\*(.+?)\*\*", r"<ins>\1</ins>", marque))
            lignes.append(f'<div class="alinea"><small>{e(ou)}</small><p>{marque}</p></div>')
        return "".join(lignes)

    @staticmethod
    def chiffres(c: dict, titre: str = "Chiffrage") -> str:
        cout = c["cout_milliards"]
        effet = (
            "Équilibrée"
            if abs(c["cout_points"]) < 0.005
            else f"{'Coûte' if cout > 0 else 'Rapporte'} {nombre(abs(cout), 1, False)} milliards d'euros par an"
            + (f", en euros de {c['euros']}" if "euros" in c else "")
        )
        quintiles = "".join(f"<tr><td>{e(n)}</td><td>{nombre(a)} %</td><td>{nombre(b)} %</td></tr>" for n, a, b in c["quintiles"])
        ecoles = "".join(f"<tr><td>{e(n)}</td><td>{nombre(a)} %</td><td>{nombre(b)}</td></tr>" for n, a, b in c["ecoles"])
        return (
            f"<h2>{e(titre)}</h2><p>{e(c['nom'])}. {effet}, avant toute réaction. En {c['annee']}, par rapport à ne rien faire : "
            f"PIB {nombre(c['pib'])} %, emploi {nombre(c['emploi'])} %, dette {nombre(c['dette'])} point de PIB.</p>"
            '<div class="defile"><table><tr><th>Pouvoir d\'achat</th><th>Le premier jour</th><th>En '
            + str(c["annee"])
            + "</th></tr>"
            f"{quintiles}</table></div><p><small>{nombre(c['perdants'], 0, False)} % des ménages sont dans un groupe qui perd le premier jour.</small></p>"
            '<details><summary>Ce que dit chaque école économique</summary><div class="defile"><table><tr><th>École</th><th>PIB</th><th>Dette, points</th></tr>'
            f"{ecoles}</table></div></details><p><small>Ordre de grandeur pour débattre, pas un chiffrage officiel. Hypothèse écrite avant le calcul : {e(c['hypothese'])}</small></p>"
        )

    @staticmethod
    def _valeur(c: Changement, x) -> str:
        def un(v: float, unite: str) -> str:
            return ecrire(Decimal(repr(round(100 * v if unite == "%" else v, 8))).normalize(), unite)

        if c.genre == PARAMETRES:
            return un(x, {"part": "%", "€": "€"}.get(c.unite, c.unite or ""))
        return "<br>".join(f"{un(taux, '%')} au-delà de {un(seuil, '€')}" for seuil, taux in x if seuil or taux)

    def fabrique(self, p: Proposition, texte: Texte, chiffrage: dict | None) -> str:
        """From the text to the rule: each figure of the law that changes, where the text says it, and who it touches."""
        x = self.g.concordance(p, texte, chiffrage)
        if x is None:
            return ""
        lignes = ""
        for c, liens in x.liens:
            lieux = dict.fromkeys(f"Article {y.lieu[0]}, alinéa {y.lieu[1]}" for y in liens if y.lieu)
            absents = ", ".join(ecrire(y.chiffre, y.unite) for y in liens if not y.lieu)
            ou = "<br>".join(map(e, lieux)) + (f"<br><b>Le texte ne dit pas {e(absents)}</b>" if absents else "")
            lignes += f"<tr><td>{e(c.nom)}</td><td>{self._valeur(c, c.avant)}</td><td>{self._valeur(c, c.apres)}</td><td>{ou.removeprefix('<br>')}</td></tr>"
        corps = (
            "<h2>Du texte à la règle</h2><p>Voici les chiffres de la loi qui changent dans le calcul, et l'endroit où le texte les écrit.</p>"
            f'<div class="defile"><table class="mots"><tr><th>Règle</th><th>Aujourd\'hui</th><th>Proposé</th><th>Dans le texte</th></tr>{lignes}</table></div>'
        )
        if x.non_codes:
            restes = ", ".join(f"{n} (article {a}, alinéa {i})" for a, i, n in x.non_codes)
            corps += f'<p class="message">Le texte écrit aussi ces chiffres, que le calcul des règles ne reprend pas : {e(restes)}.</p>'
        gagnants, perdants = chiffrage["foyers"]
        cas = "".join(f"<tr><td>{e(n)}</td><td>{nombre(g, 0)} €</td></tr>" for n, g in chiffrage["cas_types"])
        corps += (
            f"<p>Sur une année pleine, {nombre(gagnants, 1, False)} millions de foyers y gagnent, {nombre(perdants, 1, False)} millions y perdent.</p>"
            f'<details><summary>Ce que cela change pour des foyers types, par mois</summary><div class="defile"><table><tr><th>Foyer</th><th>Revenu disponible</th></tr>{cas}</table></div></details>'
            "<p><small>L'app compare des chiffres, pas le sens : relisez que la bonne règle a été changée.</small></p>"
        )
        if p.numero and texte == p.final and x.complete and self.g.etat.registre.en_vigueur_le(p.numero):
            corps += f'<p><a class="bouton" href="/propositions/{p.code}/regle.toml">Télécharger la règle codée</a></p>'
        return corps

    def _accord(self, compte: str, jeton: str, p: Proposition) -> str:
        raison = (
            "Le chiffrage déposé ne dit plus la même chose que le texte adopté."
            if p.chiffrage_final
            else "Plusieurs amendements adoptés avaient leur propre chiffrage. Aucun ne vaut pour le texte final."
        )
        corps = f"<h2>Chiffrage</h2><p>{raison} Il est à refaire.</p>"
        if compte == p.auteur or self.g.peut(compte, "signer"):
            corps += self.formulaire(
                f"/propositions/{p.code}/regle", jeton, self._chiffrage(), "Joindre le chiffrage du texte adopté"
            )
        return corps

    def proposition(self, compte: str, jeton: str, p: Proposition, message=None) -> str:
        debat, base = p.statut == DEBAT, f"/propositions/{p.code}"
        accord = {"adoptée": "Adoptée", "rejetée": "Rejetée", "retirée": "Retirée", "signée": "Signée", "publiée": "Publiée"}
        corps = (
            f"<h1>{e(p.texte.titre)}</h1><p><span class=statut>{e(accord.get(p.statut, p.statut.capitalize()))}</span> "
            f"<small>Déposée par {p.auteur} le {jour(p.jour)}</small></p>"
        )
        if p.origine:
            corps += f'<p><a href="{self.chemin_participation(p.origine)}">Née de la participation : {e(self.g.titre_participation(p.origine))}</a></p>'
        if p.expose:
            corps += paragraphes(p.expose)
        if p.seance or p.decision:
            corps += f'<p><a href="/seances/{p.seance or p.decision}">Voir la séance</a></p>'
        if self.g.lieux_pour(p.code):
            corps += f'<p><a href="/assistant?sur={p.code}">Poser une question à l\'IA sur ce texte</a></p>'
        corps += self._suite(compte, jeton, p)
        if p.final and p.final != p.texte:
            corps += "<h2>Ce que les amendements ont changé</h2>" + self.differences(p.texte, p.final)
        corps += f"<h2>{'Texte adopté' if p.final else 'Texte'}</h2>" + self._texte(compte, jeton, p, debat)
        c = p.chiffrage_final if p.final else p.chiffrage
        if self.g.regle_a_accorder(p):
            corps += self._accord(compte, jeton, p)
        elif c:
            corps += self.chiffres(c)
        corps += self.fabrique(p, p.final or p.texte, c)
        corps += self._amendements(compte, jeton, p, debat)
        if debat and p.auteur == compte:
            corps += '<div class="rangee">' + self.formulaire(f"{base}/retirer", jeton, "", "Retirer ma proposition") + "</div>"
        return self.cadre(p.texte.titre, corps, compte, message)

    def _suite(self, compte: str, jeton: str, p: Proposition) -> str:
        """What the reader can do next about an adopted text."""
        etat = self.g.etat
        if p.statut == ADOPTEE and self.g.peut(compte, "signer"):
            en_vigueur = {
                n: f"{n}, {a['objet']}"
                for n in etat.registre.en_vigueur(self.g.m.aujourdhui())
                if (a := etat.registre.actes()[n])
            }
            types = {k: k.capitalize() for k in etat.actes.types}
            contenu = f"<label for=type>Type d'acte</label>{self.liste('type', types)}" + self.champ(
                "qualite", "Votre fonction", "Présidence"
            )
            if en_vigueur:
                contenu += "<label>Décisions que ce texte remplace</label>" + "".join(
                    f'<label class="choix"><input type="checkbox" name="abroge" value="{e(n)}">{e(t)}</label>'
                    for n, t in en_vigueur.items()
                )
            return f'<div class="lavis"><h2>Signer la décision</h2>{self.formulaire(f"/propositions/{p.code}/signer", jeton, contenu + "<p>", "Signer", True)}</div>'
        if not p.numero:
            return ""
        faites = etat.registre.formalites(p.numero)
        reste = [f for f in etat.actes.formalites if f not in faites]
        lignes = [f"Décision {p.numero}."] + [f"{f.capitalize()} faite le {jour(j)}." for f, j in faites.items()]
        if debut := etat.registre.en_vigueur_le(p.numero):
            fin = etat.registre.fin_le(p.numero)
            lignes.append(f"En vigueur depuis le {jour(debut)}" + (f", jusqu'au {jour(fin)}." if fin else "."))
        boutons = ""
        if self.g.peut(compte, "publier"):
            boutons = "".join(
                self.formulaire(
                    "/actes/formalite",
                    jeton,
                    self.cache(numero=p.numero, formalite=f, retour=f"/propositions/{p.code}"),
                    {"publication": "Publier au journal"}.get(f, f"Noter : {f} faite"),
                    True,
                )
                for f in reste
            )
        return f'<div class="lavis"><p>{e(" ".join(lignes))}</p><div class="rangee">{boutons}</div></div>'

    def _texte(self, compte: str, jeton: str, p: Proposition, debat: bool) -> str:
        texte, peut = p.final or p.texte, debat and self.g.peut(compte, "debattre")
        corps = ""
        for article, alineas in texte.articles.items():
            corps += f"<h3>Article {e(article)}</h3>"
            for i, alinea in enumerate(alineas, 1):
                corps += f'<div class="alinea"><p>{e(alinea)}</p>'
                if not p.final:
                    for x in p.arguments:
                        a = x["argument"]
                        if (a.article, a.alinea) == (article, i):
                            sens = {"pour": "Pour", "contre": "Contre", "question": "Question"}[a.sens]
                            corps += f'<div class="avis"><b>{sens}</b>, {a.auteur} : {e(a.propos)}</div>'
                if peut:
                    sens = self.liste("sens", {"pour": "Pour", "contre": "Contre", "question": "Question"}).replace(
                        ' id="sens"', ' aria-label="Votre position"'
                    )
                    propos = '<label>Votre argument<textarea name="propos" required></textarea></label>'
                    formulaire = self.formulaire(
                        f"/propositions/{p.code}/arguments",
                        jeton,
                        self.cache(article=article, alinea=i) + sens + propos,
                        "Publier",
                    )
                    corps += f"<details><summary>Donner un argument</summary>{formulaire}</details>"
                corps += "</div>"
        return corps

    def _amendements(self, compte: str, jeton: str, p: Proposition, debat: bool) -> str:
        corps = "<h2>Amendements</h2>"
        if debat and self.g.peut(compte, "amender"):
            corps += (
                f'<div class="rangee"><a class="bouton" href="/propositions/{p.code}/amender">Proposer un amendement</a></div>'
            )
        if not p.amendements:
            return corps + "<p>Aucun amendement.</p>"
        for n, d in p.amendements.items():
            etat = "retiré" if d.retire else "adopté" if n in p.adoptes else "non retenu" if p.issue else ""
            corps += f"<h3>Amendement {n}, {d.amendement.auteur}{f', {etat}' if etat else ''}</h3>"
            corps += self._amendement(p, d)
            if debat and not d.retire and d.amendement.auteur == compte:
                corps += self.formulaire(f"/propositions/{p.code}/amendements/{n}/retirer", jeton, "", "Retirer mon amendement")
        return corps

    def _amendement(self, p: Proposition, d: Depot) -> str:
        corps = self.differences(p.texte, appliquer(p.texte, [d.amendement]).texte)
        corps += paragraphes(d.amendement.expose)
        if d.chiffrage:
            regle = self.fabrique(p, appliquer(p.texte, [d.amendement]).texte, d.chiffrage)
            corps += f"<details><summary>Son chiffrage</summary>{self.chiffres(d.chiffrage, 'Chiffrage avec cet amendement')}{regle}</details>"
        return corps

    # --- Sittings

    def seances(self, compte: str, jeton: str, message=None) -> str:
        etat, corps = self.g.etat, "<h1>Séances</h1>"
        if self.g.peut(compte, "presider"):
            choix = [p for p in etat.propositions.values() if p.statut == DEBAT]
            if choix:
                contenu = self.champ("jour", "Jour de la séance", self.g.m.aujourdhui().isoformat(), type_="date")
                contenu += "<label>Ordre du jour</label>" + "".join(
                    f'<label class="choix"><input type="checkbox" name="proposition" value="{p.code}">{e(p.texte.titre)}</label>'
                    for p in choix
                )
                contenu += '<label class="choix"><input type="checkbox" name="secret" value="oui">Voter à bulletin secret</label>'
                manquees = {
                    v.code: f"Séance du {jour(v.convocation.seance)}, sans quorum" for v in etat.seances.values() if v.sans_quorum
                }
                if manquees and etat.assemblee.seconde_convocation is not None:
                    contenu += (
                        f"<label for=apres>Après une séance sans quorum</label>{self.liste('apres', {'': 'Non'} | manquees)}"
                    )
                contenu += "<p><small>Une fois la séance convoquée, les amendements ne peuvent plus changer.</small></p>"
                corps += f'<div class="lavis"><h2>Convoquer une séance</h2>{self.formulaire("/seances", jeton, contenu, "Convoquer", True)}</div>'
            else:
                corps += "<p>Aucune proposition en débat à mettre à l'ordre du jour.</p>"
        lignes = ""
        for v in reversed(etat.seances.values()):
            statut = "terminée" if v.pv else "en cours" if v.ouverte else "convoquée"
            titres = ", ".join(
                etat.propositions[c].texte.titre for c in dict.fromkeys(x["proposition"] for x in v.points.values())
            )
            lignes += f'<li><a href="/seances/{v.code}">Séance du {jour(v.convocation.seance)}</a> <span class="statut">{statut}</span><br><small>{e(titres)}</small></li>'
        corps += f'<ul class="liste">{lignes}</ul>' if lignes else "<p>Aucune séance pour l'instant.</p>"
        return self.cadre("Séances", corps, compte, message, "/seances")

    def rang(self, v: Vive) -> str:
        votes = len(self.g.ont_vote(v)) if v.scrutin else 0
        return f"{self.g.etat.rang}.{votes}"

    def seance(self, compte: str, jeton: str, v: Vive, message=None) -> str:
        base = f"/seances/{v.code}"
        if v.pv:
            corps = f'<div class="rangee"><a class="bouton" href="{base}/proces-verbal.json">Télécharger les données</a></div>'
            return self.cadre(
                "Procès-verbal",
                self._hausser(md(rediger(v.pv))) + corps,
                compte,
                message,
            )
        corps = f'<div data-suivre="{base}/rang" data-rang="{self.rang(v)}"><h1>Séance du {jour(v.convocation.seance)}</h1>'
        corps += self._presence(compte, jeton, v, base) + (self._vote(compte, jeton, v, base) if v.ouverte else "")
        corps += "<h2>Ordre du jour</h2><ul class=liste>"
        for p in v.convocation.points:
            x = v.points[p.code]
            r = v.resultats.get(p.code)
            etat = (
                r.issue
                if r
                else f"tombé, {v.tombes[p.code]}"
                if p.code in v.tombes
                else "vote en cours"
                if v.scrutin and v.scrutin["point"] == p.code
                else "à venir"
            )
            corps += f'<li><a href="/propositions/{x["proposition"]}">{e(p.objet)}</a> <span class="statut">{e(etat or "non tranché")}</span>'
            if r:
                corps += f"<br><small>{e(', '.join(f'{k} {n}' for k, n in r.decompte.items()))}. {e(r.motif)}</small>"
            corps += "</li>"
        return self.cadre("Séance", corps + "</ul></div>", compte, message)

    def _presence(self, compte: str, jeton: str, v: Vive, base: str) -> str:
        f, preside, corps = self.formulaire, self.g.peut(compte, "presider"), ""
        boutons = []
        if not v.s:
            corps += f"<p>Convoquée par {v.par}. Elle n'est pas encore ouverte.</p>"
            if preside:
                boutons = [
                    f(f"{base}/ouvrir", jeton, "", "Ouvrir la séance", True),
                    f(f"{base}/annuler", jeton, "", "Annuler la séance"),
                ]
        else:
            comptes, requis = v.s.quorum()
            pouvoirs = "".join(f"<br>{a} a donné pouvoir à {p}" for a, p in v.s.pouvoirs.items())
            presents = ", ".join(m for m in v.s.membres if m in v.s.presents)
            corps += f"<p>Présidence : {v.s.president}<br>Présents, {len(v.s.presents)} sur {len(v.s.membres)} : {presents}{pouvoirs}<br>Quorum {'atteint' if comptes >= requis else 'non atteint'} : {comptes} comptés, {requis} requis</p>"
            if not v.scrutin:
                present = compte in v.s.presents
                if compte in v.s.membres and not present:
                    boutons.append(f(f"{base}/arriver", jeton, "", "Je suis là", True))
                if present and compte != v.s.president:
                    boutons.append(f(f"{base}/quitter", jeton, "", "Je quitte la séance"))
                    if preside:
                        boutons.append(f(f"{base}/presider", jeton, "", "Prendre la présidence"))
        annonces = "".join(f"<br>{a} donne pouvoir à {p}" for a, p in v.pouvoirs_annonces.items())
        if annonces:
            corps += f"<p>Pouvoirs annoncés :{annonces}</p>"
        if boutons:
            corps += f'<div class="rangee">{"".join(boutons)}</div>'
        if compte in v.pouvoirs_annonces:
            corps += f'<div class="rangee">{f(f"{base}/reprendre-pouvoir", jeton, "", "Reprendre mon pouvoir")}</div>'
        elif (
            self.g.peut(compte, "voter")
            and self.g.etat.assemblee.pouvoirs
            and not v.scrutin
            and not (v.s and (compte in v.s.presents or compte in v.s.pouvoirs))
        ):
            autres = {
                m: self.g.m.noms().get(m, ANONYME)
                for m in self.g.etat.mandats.titulaires("voter", self.g.m.aujourdhui())
                if m != compte
            }
            if autres:
                contenu = f'<label for="porteur">Qui vote pour vous</label>{self.liste("porteur", autres)}<p>'
                corps += f"<details><summary>Je serai absent, je donne mon pouvoir</summary>{f(f'{base}/pouvoir', jeton, contenu, 'Donner mon pouvoir')}</details>"
        return corps

    def _vote(self, compte: str, jeton: str, v: Vive, base: str) -> str:
        f, corps = self.formulaire, ""
        objets = {p.code: p.objet for p in v.convocation.points}
        if v.scrutin:
            code, faits = v.scrutin["point"], self.g.ont_vote(v)
            x = v.points[code]
            p = self.g.etat.propositions[x["proposition"]]
            contenu = self._amendement(p, p.amendements[x["amendement"]]) if x["amendement"] else self._ensemble(v, p)
            corps += f'<div class="lavis"><h2>Vote en cours : {e(objets[code])}</h2>{contenu}'
            corps += "<p>Bulletin secret : une fois déposé, il ne se reprend pas.</p>" if v.scrutin["secret"] else ""
            for votant in v.voix_de(compte):
                deja = votant in faits
                titre = "Votre vote" if votant == compte else f"Le vote de {votant}, par pouvoir"
                if deja and v.scrutin["secret"]:
                    corps += f"<p>{titre} : déposé.</p>"
                    continue
                actuel = f" : {v.scrutin['bulletins'][votant]}. Vous pouvez encore changer." if deja else ""
                boutons = "".join(
                    f(f"{base}/voter", jeton, self.cache(scrutin=v.scrutin["code"], choix=c, pour=votant), t)
                    for c, t in (("pour", "Pour"), ("contre", "Contre"), ("abstention", "Je m'abstiens"))
                )
                corps += f'<p><b>{titre}</b>{e(actuel)}</p><div class="rangee">{boutons}</div>'
            attendus = [m for m in v.votants() if m not in faits]
            corps += f"<p>Votes déposés : {len(faits)} sur {len(v.votants())}.{' Attendus : ' + ', '.join(attendus) if attendus else ''}</p>"
            if v.s.president == compte:
                corps += f'<div class="rangee">{f(f"{base}/clore", jeton, "", "Clore et compter", True)}{f(f"{base}/annuler-vote", jeton, "", "Annuler ce vote")}</div>'
            return corps + "</div>"
        if v.s.president != compte:
            return "<p>En attente de la présidence.</p>"
        suivant = v.suivant()
        boutons = (
            f(f"{base}/scrutin", jeton, self.cache(point=suivant), f"Mettre aux voix : {objets[suivant]}", True)
            if suivant
            else ""
        )
        return corps + f'<div class="rangee">{boutons}{f(f"{base}/lever", jeton, "", "Lever la séance", not suivant)}</div>'

    def _ensemble(self, v: Vive, p: Proposition) -> str:
        final = self.g.etat.texte_amende(v, p.code)
        if final == p.texte:
            return "<p>Le texte est mis aux voix sans changement.</p>"
        return "<p>Le texte est mis aux voix avec ces changements déjà adoptés.</p>" + self.differences(p.texte, final)

    # --- Journal, members, one's own account

    def journal(self, compte: str | None) -> str:
        r, m = self.g.etat.registre, self.g.m
        debut = date.fromisoformat(r.entrees[0]["jour"]) if r.entrees else m.aujourdhui()
        vigueur = "".join(f"<li>{n}, {e(r.actes()[n]['objet'])}</li>" for n in r.en_vigueur(m.aujourdhui()))
        texte = r.journal(debut, m.aujourdhui()).replace(f", {r.institution},", "", 1)
        corps = self._hausser(md(texte))
        corps += f"<h2>En vigueur aujourd'hui</h2><ul>{vigueur}</ul>" if vigueur else ""
        erreurs = [*self.g.controler(), *r.verifier()]
        etat = " ".join(erreurs) if erreurs else "Rien n'a été modifié après coup dans l'historique du groupe."
        corps += f'<h2>Vérification</h2><p>{e(etat)}</p><p><small>Notez l\'empreinte ci-dessus ailleurs : elle permettra de montrer plus tard que la fin du registre n\'a pas été coupée.</small></p><a class="bouton" href="/journal.jsonl">Télécharger le registre</a>'
        return self.cadre("Journal", corps, compte, ici="/journal")

    def membres(self, compte: str, jeton: str, message=None, lien: str | None = None) -> str:
        etat, m = self.g.etat, self.g.m
        organise, aujourdhui, roles = (
            self.g.peut(compte, ORGANISER),
            m.aujourdhui(),
            {k: r["nom"] for k, r in etat.droits.roles.items()},
        )
        corps = "<h1>Membres</h1>"
        if organise:
            corps += '<p><a href="/activites">Ce que fait le groupe</a></p>'
        if lien:
            corps += (
                '<div class="lavis"><h2>Le lien est prêt</h2><p>Il sert une seule fois, pendant 30 jours. Il ne sera plus affiché.</p>'
                f'<input type="text" id="a-copier" readonly value="{e(lien)}" aria-label="Lien"><p></p><button id="copier" class=fort>Copier le lien</button></div>'
            )
        corps += '<ul class="liste">'
        for c, nom in sorted(m.personnes().items(), key=lambda x: x[1].casefold()):
            corps += f"<li><b>{e(nom)}</b>"
            for x in etat.mandats.de(c):
                if x.fin is not None and x.fin <= aujourdhui:
                    continue
                dates = f"depuis le {jour(x.debut)}" if x.debut <= aujourdhui else f"à partir du {jour(x.debut)}"
                dates += f", jusqu'au {jour(x.fin)}" if x.fin else ""
                retrait = self.formulaire("/roles/retirer", jeton, self.cache(code=x.code), "Retirer") if organise else ""
                corps += f'<div class="rangee"><span>{e(roles[x.role])}, {dates}</span>{retrait}</div>'
            if organise:
                choix = self.liste("role", roles).replace(' id="role"', "")  # the list appears once for each member
                contenu = (
                    self.cache(personne=c)
                    + f"<label>Rôle{choix}</label><label>Du<input type=date name=debut value={aujourdhui}></label><label>Jusqu'au, facultatif<input type=date name=fin></label><p>"
                )
                retour = (
                    self.formulaire("/retours", jeton, self.cache(personne=c), "Créer un lien de retour") if c != compte else ""
                )
                corps += f"<details><summary>Donner un rôle, ou rendre l'accès</summary>{self.formulaire('/roles', jeton, contenu, 'Donner ce rôle')}{retour}</details>"
            corps += "</li>"
        corps += "</ul>" + self._organisations(jeton, organise, roles)
        if organise:
            cases = "".join(
                f'<label class="choix"><input type="checkbox" name="role" value="{k}"{" checked" if k == "membre" else ""}>{e(n)}</label>'
                for k, n in roles.items()
            )
            corps += "<h2>Inviter quelqu'un</h2>" + self.formulaire(
                "/invitations", jeton, cases + "<p>", "Créer un lien d'invitation", True
            )
            ouverts = m.liens_ouverts()
            if ouverts:
                corps += (
                    "<h3>Liens encore ouverts</h3><ul class=liste>"
                    + "".join(
                        f'<li><div class="rangee"><span>{"Retour de " + x["compte"] if x["compte"] else "Invitation, " + e(", ".join(roles[r] for r in json.loads(x["roles"])))}, jusqu\'au {jour(x["fin"])}</span>{self.formulaire("/liens/revoquer", jeton, self.cache(id=x["id"]), "Révoquer")}</div></li>'
                        for x in ouverts
                    )
                    + "</ul>"
                )
            corps += '<h2>Journal des accès</h2><p>Qui est entré, et ce qui a touché aux comptes. Chaque personne voit aussi ce qui la concerne sur sa page.</p><p><a class="bouton" href="/acces.csv">Télécharger le journal des accès</a></p>'
        corps += self.sauvegardes() if organise else ""
        corps += (
            "<h2>Ce que permet chaque rôle</h2><ul>"
            + "".join(
                f"<li><b>{e(r['nom'])}</b> : {e(', '.join(DROITS[d] for d in r['droits']))}</li>"
                for r in etat.droits.roles.values()
            )
            + f"</ul><p><small>Règles du groupe : {e(etat.assemblee.nom)}, {e(etat.vote.nom)}, {e(etat.actes.nom)}.</small></p>"
        )
        return self.cadre("Membres", corps, compte, message, "/membres")

    def _dates(self, x) -> str:
        debut = f"depuis le {jour(x.debut)}" if x.debut <= self.g.m.aujourdhui() else f"à partir du {jour(x.debut)}"
        return debut + (f", jusqu'au {jour(x.fin)}" if x.fin else "")

    def _en_cours(self, pouvoirs: list) -> list:
        return [x for x in pouvoirs if x.fin is None or x.fin > max(x.debut, self.g.m.aujourdhui())]

    def _organisations(self, jeton: str, organise: bool, roles: dict[str, str]) -> str:
        mandats, m = self.g.etat.mandats, self.g.m
        siennes = {c: n for c, n in m.noms().items() if c in mandats.organisations}
        if not siennes and not organise:
            return ""
        personnes = self.liste("personne", m.personnes()).replace(' id="personne"', "")
        corps = "<h2>Organisations membres</h2><p>Une association ou une entreprise peut être membre. Des personnes agissent en son nom.</p><ul class=liste>"
        for c, nom in sorted(siennes.items(), key=lambda x: x[1].casefold()):
            corps += f"<li><b>{e(nom)}</b>"
            for x in self._en_cours(mandats.de(c)):
                retrait = self.formulaire("/roles/retirer", jeton, self.cache(code=x.code), "Retirer") if organise else ""
                corps += f'<div class="rangee"><span>{e(roles[x.role])}, {self._dates(x)}</span>{retrait}</div>'
            for x in self._en_cours([x for x in mandats.representations if x.organisation == c]):
                retrait = (
                    self.formulaire("/pouvoirs/clore", jeton, self.cache(code=x.code, retour="membres"), "Mettre fin")
                    if organise
                    else ""
                )
                corps += f'<div class="rangee"><span>Représentée par {x.personne}, {self._dates(x)}</span>{retrait}</div>'
            if organise:
                contenu = (
                    self.cache(organisation=c)
                    + f"<label>Personne{personnes}</label><label>Jusqu'au, facultatif<input type=date name=fin></label><p>"
                )
                corps += f"<details><summary>Ajouter une personne qui la représente</summary>{self.formulaire('/representations', jeton, contenu, 'Ajouter')}</details>"
            corps += "</li>"
        corps += "</ul>"
        if organise:
            possibles = {k: n for k, n in roles.items() if not PERSONNELS & set(self.g.etat.droits.roles[k]["droits"])}
            role = self.liste("role", possibles, "membre").replace(' id="role"', "")
            contenu = (
                f'<label>Nom<input type="text" name="nom" required></label><label>Rôle{role}</label>'
                f"<label>Personne qui la représente{personnes}</label><p>"
            )
            corps += f"<details><summary>Ajouter une organisation</summary>{self.formulaire('/organisations', jeton, contenu, 'Ajouter')}</details>"
        return corps

    def _agir_pour(self, compte: str, jeton: str, pour: str | None) -> str:
        siennes = self.g.representees(compte)
        if not siennes:
            return ""
        boutons = "".join(
            self.formulaire(
                "/moi/agir",
                jeton,
                self.cache(pour=x or ""),
                f"Au nom de {self.g.m.noms().get(x, ANONYME)}" if x else "En mon nom",
            )
            for x in (None, *siennes)
            if x != pour
        )
        return f"<h2>Au nom de qui j'agis</h2><p>En ce moment : {pour or 'en votre nom'}. Vous restez noté comme la personne qui a agi.</p><div class=rangee>{boutons}</div>"

    def _delegations(self, compte: str, jeton: str) -> str:
        mandats, aujourdhui = self.g.etat.mandats, self.g.m.aujourdhui()
        lignes = ""
        for d in self._en_cours([d for d in mandats.delegations if compte in (d.de, d.a)]):
            sens = f"À {d.a}" if d.de == compte else f"De {d.de}"
            quoi = ", ".join(DROITS[x] for x in d.droits)
            fin = self.formulaire("/pouvoirs/clore", jeton, self.cache(code=d.code), "Mettre fin")
            lignes += f'<li><div class="rangee"><span>{sens} : {e(quoi)}, {self._dates(d)}</span>{fin}</div></li>'
        miens = [x for x in mandats.regles.delegables if mandats.detient(compte, x, aujourdhui)]
        autres = {c: n for c, n in self.g.m.personnes().items() if c != compte}
        if not lignes and not (miens and autres):
            return ""
        corps = f"<h2>Mes délégations</h2>{f'<ul class=liste>{lignes}</ul>' if lignes else ''}"
        if miens and autres:
            cases = "".join(
                f'<label class="choix"><input type="checkbox" name="droit" value="{x}">{e(DROITS[x])}</label>' for x in miens
            )
            contenu = (
                f"<label>À qui{self.liste('personne', autres)}</label><label>Pour quoi</label>{cases}"
                f"<label>Du<input type=date name=debut value={aujourdhui}></label><label>Jusqu'au, ce jour non compris<input type=date name=fin required></label><p>"
            )
            corps += f"<details><summary>Déléguer</summary><p>Vous gardez vos droits et pouvez y mettre fin à tout moment. La personne ne peut pas déléguer à son tour.</p>{self.formulaire('/delegations', jeton, contenu, 'Déléguer')}</details>"
        return corps

    def moi(self, compte: str, jeton: str, pour: str | None = None, message=None) -> str:
        m = self.g.m
        cles = m.cles_de(compte)
        corps = f'<h1>{compte}</h1><p class="message" id="message-cle" role="alert" hidden></p><h2>Mes clés d\'accès</h2><ul class="liste">'
        for i, c in enumerate(cles, 1):
            retrait = self.formulaire("/moi/cles/retirer", jeton, self.cache(cle=c["id"]), "Retirer") if len(cles) > 1 else ""
            corps += f'<li><div class="rangee"><span>Clé {i}, créée le {jour(c["creee_le"])}</span>{retrait}</div></li>'
        corps += f'</ul><form data-cle action="/moi/cles"><input type="hidden" name="jeton" value="{e(jeton)}"><button>Ajouter une clé, pour un autre appareil</button></form>'
        nom = f'<label>Mon nom<input type="text" name="nom" value="{e(m.personnes().get(compte, ""))}" required></label><p>'
        corps += f"<h2>Mes données</h2>{self.formulaire('/moi/nom', jeton, nom, 'Changer mon nom')}"
        corps += '<div class="rangee"><a class="bouton" href="/moi/donnees.json">Télécharger mes données</a></div>'
        corps += self._agir_pour(compte, jeton, pour) + self._delegations(compte, jeton)
        lignes = "".join(
            f"<tr><td>{jour(a['instant'])} {e(a['instant'][11:16])} UTC</td><td>{e(a['genre'])}</td><td>{a['par'] or ''}</td></tr>"
            for a in m.acces(compte)[:50]
        )
        corps += f'<h2>Ce qui a touché à mon compte</h2><div class="defile"><table><tr><th>Quand</th><th>Quoi</th><th>Par</th></tr>{lignes}</table></div>'
        corps += f'<h2>Sortir</h2><div class="rangee">{self.formulaire("/sortie", jeton, "", "Sortir")}{self.formulaire("/moi/sorties", jeton, "", "Sortir de tous mes appareils")}</div>'
        fermer = self.formulaire(
            "/moi/fermer",
            jeton,
            '<label class="choix"><input type="checkbox" name="certain" value="oui" required>Je ferme mon compte pour toujours</label>',
            "Fermer mon compte",
        )
        corps += f"<details><summary>Fermer mon compte</summary><p>Votre nom, vos clés et votre courrier sont effacés. Vos demandes sans réponse sont retirées, et toutes restent gardées le temps dit dans « Vie privée ». Vos votes publics, vos textes et vos signatures restent, sous la mention « {ANONYME} ». Un nom écrit dans un texte n'est pas effacé.</p>{fermer}</details>"
        return self.cadre("Mon compte", corps, compte, message, "/moi")

    def refus(self, compte: str | None, titre: str, message: str) -> str:
        return self.cadre(titre, f'<h1>{e(titre)}</h1><p>{e(message)}</p><p><a href="/">Revenir au début</a></p>', compte)
