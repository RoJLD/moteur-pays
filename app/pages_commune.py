"""The pages of the town hall: its council, its acts, and the desks of those who work there."""

import re
from datetime import date
from functools import partial

from app.commune import PLUS
from app.gestes import liens_gestes
from app.gestes_commune import GESTES_OUVERTURE, Guichet
from app.html import e, jour, md, paragraphes, pluriel
from app.pages_personnel import AVERTIR_PAIE
from app.personnel import compte_et_nom
from modules.commune.services import en_mots
from modules.deliberation.assemblees import rediger
from modules.registres.champs import DATE, Champ

AVERTIR_MAIRIE = "Aucun agent de mairie, préfet, juge ni juriste n'a relu cette mairie. Elle sert à essayer et à débattre, pas à tenir une vraie commune."
AVERTIR_CIVIL = "Aucun officier d'état civil n'a relu ces actes. Ce sont des copies de travail : seul le registre signé fait foi, et l'app ne le remplace pas."
GUICHETS_NOMMES = {
    "conseil": ("Conseil municipal", "Ses séances, son ordre du jour et ses membres"),
    "actes": ("Actes", "Délibérations, arrêtés et décisions"),
    "comptes": ("Comptes", "Budget, factures et trésorerie de la commune"),
    "biens": ("Biens", "Ce que la commune possède"),
    "personnel": ("Personnel", "Contrats, congés et paie"),
    "etat-civil": ("État civil", "Naissances, mariages et décès"),
    "services": ("Services", "Cantine, accueil du soir, salle des fêtes"),
    "courrier": ("Courrier reçu", "Qui doit répondre, et avant quand"),
    "urbanisme": ("Urbanisme", "La carte, le plan, les demandes de permis et la taxe"),
    "abonnements": ("Eau, déchets", "Abonnements, relevés, factures et vraies dépenses d'une ville"),
}


def _liste(lignes: str, vide: str = "") -> str:
    return f'<ul class="liste">{lignes}</ul>' if lignes else f"<p>{vide}</p>" if vide else ""


def _retour(ou: str = "") -> str:
    return f'<p><a href="/commune/{ou}">{GUICHETS_NOMMES[ou][0]}</a></p>' if ou else '<p><a href="/commune">La mairie</a></p>'


class PagesCommune:
    def _gestes_commune(self, compte: str, ou: str, objet: str = "") -> str:
        x = self.g.guichet(compte, ou, objet)
        base = f"/commune/{ou}" + (f"/{objet}" if objet else "")
        return liens_gestes(base, self.g.gestes_commune(compte, ou, x))

    def _page_commune(self, compte: str, titre: str, corps: str) -> str:
        return self.cadre(titre, corps, compte, self._mot(compte), "/commune")

    def commune(self, compte: str) -> str:
        g, x, mairie = self.g, self.g.guichet(compte, "conseil"), self.g.etat.mairie
        c, corps = x.c, f'<h1>{e(mairie.nom)}</h1><p class="message">{AVERTIR_MAIRIE}</p>'
        if not c.journal:
            corps += "<p>La mairie n'a encore personne. Elle commence avec le conseil élu.</p>"
            if "installation" in g.gestes_commune(compte, "conseil", x):
                corps += '<div class="rangee"><a class="bouton fort" href="/commune/conseil/installation">Installer le conseil</a></div>'
            return self._page_commune(compte, mairie.nom, corps)
        if maire := c.maire(x.jour):
            corps += f"<p>Maire : <b>{e(c.nom(maire))}</b>."
            adjoints = [e(c.nom(p)) for p in c.en_place(c.regles.adjoint, x.jour)]
            corps += f" Adjoints : {', '.join(adjoints)}.</p>" if adjoints else "</p>"
        if c.peut(compte, "conseil", x.jour) and (taches := c.a_faire(x.jour)):
            corps += (
                "<h2>À faire</h2><ul>"
                + "".join(f"<li>{e(quoi)}{f', avant la fin du {jour(q)}' if q else ''}</li>" for q, quoi in taches)
                + "</ul>"
            )
        lignes = ""
        for ou, (nom, quoi) in GUICHETS_NOMMES.items():
            ouvert = ou in x.carnet.plus if ou in PLUS else ou in ("conseil", "actes", "comptes", "biens") or g.sert(compte, ou)
            if ouvert or (ou == "personnel" and g.mes_contrats_communaux(compte)):
                lignes += f'<li><a href="/commune/{ou}">{nom}</a><br><small>{quoi}</small></li>'
        corps += f"<h2>Les services de la mairie</h2>{_liste(lignes)}"
        ouvrir = {k: f for k, f in g.gestes_commune(compte, "conseil", x).items() if k in GESTES_OUVERTURE}
        corps += liens_gestes("/commune/conseil", ouvrir, "Ouvrir un service de plus")
        r = mairie.regles
        return self._page_commune(compte, mairie.nom, corps + f"<p><small>{e(r.nom)}. {e(r.source)}.</small></p>")

    # --- The council

    def commune_conseil(self, compte: str) -> str:
        x = self.g.guichet(compte, "conseil")
        c, gestes = x.c, self.g.gestes_commune(compte, "conseil", x)
        points = {k: f for k, f in gestes.items() if k.startswith("point-")}
        corps = "<h1>Conseil municipal</h1>"
        corps += liens_gestes("/commune/conseil", {k: f for k, f in gestes.items() if k not in {*points, *GESTES_OUVERTURE}})
        if points:
            corps += f"<h2>Ajouter un point à l'ordre du jour</h2>{liens_gestes('/commune/conseil', points, 'Choisir quoi')}"
        if x.carnet.points and self.g.sert(compte, "conseil"):
            lignes = "".join(
                f"<li>{e(p['objet'])}{self._gestes_commune(compte, 'conseil', k)}</li>" for k, p in x.carnet.points.items()
            )
            corps += f"<h2>Ordre du jour en préparation</h2>{_liste(lignes)}"
        lignes = ""
        for k, r in sorted(c.etat.reunions.items(), key=lambda y: y[1].seance, reverse=True):
            points = pluriel(len(r.points), "point")[0]
            etat = "procès-verbal prêt" if r.pv else "à venir" if r.seance >= x.jour else "à enregistrer"
            lignes += f'<li><a href="/commune/conseil/{k}">Séance du {jour(r.seance)}</a> <span class="statut">{etat}</span><br><small>{points}</small></li>'
        corps += f"<h2>Séances</h2>{_liste(lignes, 'Aucune séance pour le moment.')}"
        roles = {k: f.nom for k, f in c.regles.fonctions.items()}
        membres = "".join(
            f"<li>{e(c.nom(p))}{''.join(f', {e(roles[k]).lower()}' for k in (c.regles.maire, c.regles.adjoint) if p in c.en_place(k, x.jour))}</li>"
            for p in c.conseil(x.jour)
        )
        agents = "".join(
            f"<li>{e(f.nom)} : {', '.join(e(x.noms.get(p, 'compte fermé')) for p in c.en_place(k, x.jour))}</li>"
            for k, f in c.regles.fonctions.items()
            if not f.elue and c.en_place(k, x.jour)
        )
        corps += f"<h2>Membres du conseil</h2><ul>{membres}</ul><h2>Agents</h2><ul>{agents}</ul>"
        return self._page_commune(compte, "Conseil municipal", corps + _retour())

    def commune_seance(self, compte: str, code: str) -> str:
        x = self.g.guichet(compte, "conseil", code)
        if (r := x.reunion) is None:
            return self.commune_conseil(compte)
        titre = f"Séance du {jour(r.seance)}"
        corps = f"<h1>{titre}</h1><p>Convoquée le {jour(r.envoyee)}{', en urgence : ' + e(r.urgence) if r.urgence else ''}.</p>"
        corps += self._gestes_commune(compte, "conseil", code)
        if r.pv:
            texte = self._nommer_elus(x, rediger(r.pv).split("\n\n", 1)[1])
            corps += "<h2>Procès-verbal</h2>" + md(texte.replace("\n## ", "\n### ")).replace("h4>", "h3>")
            actes = {a["objet"]: n for n, a in x.c.actes.actes().items() if a["decide_le"] == r.seance.isoformat()}
            liens = "".join(
                f'<li><a href="/commune/actes/{n}">{n}</a>, {e(objet)}</li>'
                for objet, n in actes.items()
                if self._acte_lisible(compte, x, n)
            )
            corps += f"<h2>Actes</h2><ul>{liens}</ul>" if liens else ""
        else:
            corps += "<h2>Ordre du jour</h2>"
            for n, p in enumerate(r.points, 1):
                corps += f"<h3>{n}. {e(p['objet'])}</h3>" + self._texte_du_point(x, p)
        return self._page_commune(compte, titre, corps + _retour("conseil"))

    @staticmethod
    def _nommer_elus(x: Guichet, texte: str) -> str:
        codes = sorted(x.c.etat.elus, key=len, reverse=True)
        noms = {**x.noms, **{k: v.nom for k, v in x.c.etat.elus.items()}}
        motif = "|".join(map(re.escape, dict.fromkeys([*codes, *x.noms])))
        return re.sub(rf"\b(?:{motif})\b", lambda m: noms[m[0]], texte) if motif else texte

    @staticmethod
    def _texte_du_point(x: Guichet, p: dict) -> str:
        t = x.c._texte_ou_rien(p)
        if t is None:
            return ""
        return "".join("".join(f"<p>{e(a)}</p>" for a in article) for article in t.articles.values())

    def _acte_lisible(self, compte: str, x: Guichet, numero: str) -> bool:
        return "publication" in x.c.actes.formalites(numero) or self.g.sert(compte, "actes")

    # --- Acts

    @staticmethod
    def _etat_acte(x: Guichet, numero: str) -> str:
        a = x.c.actes
        if numero in a._annulations():
            return "annulé"
        depuis = a.en_vigueur_le(numero)
        if depuis is None:
            faites = a.formalites(numero)
            return ", ".join(f"{f} à faire" for f in a.regles.formalites if f not in faites)
        effet = x.c.etat.effets.get(numero)
        return "exécutoire, à exécuter" if effet and effet.fait is None else "exécutoire" if depuis <= x.jour else f"exécutoire le {jour(depuis)}"  # fmt: skip

    def commune_actes(self, compte: str) -> str:
        x = self.g.guichet(compte, "actes")
        corps, lignes = "<h1>Actes de la commune</h1>" + self._gestes_commune(compte, "actes"), ""
        for n, a in reversed(x.c.actes.actes().items()):
            if self._acte_lisible(compte, x, n):
                lignes += f'<li><a href="/commune/actes/{n}">{e(a["objet"])}</a> <span class="statut">{self._etat_acte(x, n)}</span><br><small>{n}, {e(a["organe"])}, le {jour(a["decide_le"])}</small></li>'
        corps += _liste(lignes, "Aucun acte publié pour le moment.")
        return self._page_commune(compte, "Actes", corps + _retour())

    def commune_acte(self, compte: str, numero: str) -> str:
        x = self.g.guichet(compte, "actes", numero)
        c, a = x.c, x.c.actes.actes()[numero]
        corps = f'<h1>{e(a["objet"])}</h1><p>{numero} <span class="statut">{self._etat_acte(x, numero)}</span></p>'
        corps += self._gestes_commune(compte, "actes", numero)
        for n, alineas in a["texte"]["articles"]:
            corps += f"<h2>Article {e(n)}</h2>" + "".join(paragraphes(y) for y in alineas)
        corps += f"<p>Décidé le {jour(a['decide_le'])}, {e(a['organe'])}. Signé : {e(a['signataire'])}, {e(a['qualite'])}.</p>"
        faites = "".join(f"<li>{e(f.capitalize())}, le {jour(j)}</li>" for f, j in c.actes.formalites(numero).items())
        corps += f"<h2>Formalités faites</h2><ul>{faites}</ul>" if faites else ""
        if limite := c.actes.recours_jusquau(numero, c.calendrier):
            corps += f"<p>On peut le contester devant le juge jusqu'au {jour(limite)}.</p>"
        if (seance := next((k for k, r in c.etat.reunions.items() if r.pv and r.pv["empreinte"] == a.get("proces_verbal")), None)):  # fmt: skip
            corps += f'<p><a href="/commune/conseil/{seance}">Voir la séance</a></p>'
        return self._page_commune(compte, a["objet"], corps + _retour("actes"))

    # --- Books and goods

    def commune_comptes(self, compte: str, annee: int | None) -> str:
        x = self.g.guichet(compte, "comptes")
        gestes, tient = self.g.gestes_commune(compte, "comptes", x), self.g.sert(compte, "comptes")
        corps = "<h1>Comptes de la commune</h1>"
        if tient:
            corps += "<p>Le budget, ses modifications et la clôture se votent au conseil. Ils arrivent ici quand leur acte est exécuté.</p>"
        corps += self._corps_comptes(x.c.comptes, gestes, "/commune/comptes", tient, annee)
        return self._page_commune(compte, "Comptes de la commune", corps + _retour())

    def commune_livre(self, compte: str, annee: int) -> str:
        x = self.g.guichet(compte, "comptes")
        annulable = "annulation" in self.g.gestes_commune(compte, "comptes", x)
        return self._page_commune(compte, "Livre", self._corps_livre(x.c.comptes, "/commune/comptes", annulable, annee))

    def commune_biens(self, compte: str) -> str:
        x, base = self.g.guichet(compte, "biens"), "/commune/biens"
        a_faire = x.c.patrimoine.a_faire(x.jour) if self.g.sert(compte, "biens") else []
        corps = self._corps_biens(x.reserve, base, self._gestes_commune(compte, "biens"), a_faire)
        return self._page_commune(compte, "Biens de la commune", corps + _retour())

    def commune_bien(self, compte: str, code: str) -> str:
        x = self.g.guichet(compte, "biens", code)
        corps = self._corps_bien(x.reserve, "/commune/biens", self._gestes_commune(compte, "biens", code))
        return self._page_commune(compte, x.reserve.bien.nom, corps)

    # --- Staff

    def commune_personnel(self, compte: str) -> str:
        x, base = self.g.guichet(compte, "personnel"), "/commune/personnel"
        p, liens = x.c.personnel, partial(self._gestes_commune, compte, "personnel")
        corps = f'<h1>Personnel de la commune</h1><p class="message">{AVERTIR_PAIE}</p>'
        if siens := self.g.mes_contrats_communaux(compte):
            corps += "<h2>Votre contrat</h2>" + _liste("".join(self._ligne_contrat(p, k, base) for k in siens))
        if self.g.sert(compte, "personnel"):
            corps += liens()
            for code, r in p.regles.items():
                if gestes := liens(code):
                    corps += f"<h2>{e(r.nom)}</h2>{gestes}"
            for titre, finis in (("Contrats en cours", False), ("Contrats terminés", True)):
                contrats = [k for k, y in p.contrats.items() if bool(y.fin and y.fin < x.jour) == finis]
                corps += f"<h2>{titre}</h2>{_liste(''.join(self._ligne_contrat(p, k, base) for k in contrats))}" if contrats else ""  # fmt: skip
            conges = "".join(self._conge(x.bureau, k, liens) for k, y in p.conges.items() if y.fin >= x.jour)
            corps += f"<h2>Congés à venir</h2>{_liste(conges)}" if conges else ""
            emplois = ""
            for k, q in p.postes.items():
                etat = "supprimé" if q.jusqu_au else "occupé" if p.occupant(k, x.jour) else "vacant"
                emplois += f'<li>{e(q.nom)} <span class="statut">{etat}</span><br><small>{e(q.service)}, créé par {e(q.acte)}</small></li>'
            corps += "<h2>Emplois</h2>" + _liste(emplois, "Le conseil n'a encore créé aucun emploi.")
        corps += "".join(f"<p><small>{e(r.nom)}. {e(r.source)}.</small></p>" for r in p.regles.values())
        return self._page_commune(compte, "Personnel de la commune", corps + _retour())

    def commune_contrat(self, compte: str, code: str) -> str:
        x = self.g.ouvrir_en_mairie(compte, "personnel", code).bureau
        if x.contrat is None or not code.startswith("contrat-"):
            return self.commune_personnel(compte)
        corps = self._corps_contrat(x, "/commune/personnel", partial(self._gestes_commune, compte, "personnel"))
        return self._page_commune(compte, compte_et_nom(x.contrat.personne)[1], corps)

    def commune_bulletin(self, compte: str, code: str, mois: date) -> str:
        x = self.g.ouvrir_en_mairie(compte, "personnel", code)
        employeur = x.identite or self.g.etat.mairie.nom
        return self._page_commune(
            compte, "Bulletin de paie", self._corps_bulletin(x.bureau, mois, employeur, "/commune/personnel")
        )

    # --- Civil registers

    @staticmethod
    def _qui(x: Guichet, numero: str) -> str:
        a = x.c.etat_civil.actes[numero]
        r = x.c.etat_civil.regles.registres[a.registre]
        return ", ".join(str(a.valeurs[k]) for k in r.extrait[:2] if k in a.valeurs)

    def commune_etat_civil(self, compte: str) -> str:
        x = self.g.guichet(compte, "etat-civil")
        r, corps = x.c.etat_civil.regles, f'<h1>État civil</h1><p class="message">{AVERTIR_CIVIL}</p>'
        corps += self._gestes_commune(compte, "etat-civil")
        for k, registre in r.registres.items():
            actes = [n for n, a in x.c.etat_civil.actes.items() if a.registre == k]
            lignes = "".join(
                f'<li><a href="/commune/etat-civil/{n}">{e(self._qui(x, n))}</a><br><small>{n}, dressé le {jour(x.c.etat_civil.actes[n].dresse_le)}</small></li>'
                for n in reversed(actes)
            )
            corps += f"<h2>{e(registre.nom)}</h2>" + _liste(lignes, "Aucun acte.")
        corps += f"<p><small>{e(r.nom)}. {e(r.source)}.</small></p>"
        return self._page_commune(compte, "État civil", corps + _retour())

    def commune_acte_civil(self, compte: str, numero: str) -> str:
        x = self.g.ouvrir_en_mairie(compte, "etat-civil", numero)
        a = x.c.etat_civil.actes[numero]
        r = x.c.etat_civil.regles.registres[a.registre]
        corps = f"<h1>{e(self._qui(x, numero))}</h1><p>{e(r.nom)}, acte {numero}, dressé le {jour(a.dresse_le)}.</p>"
        corps += f'<p class="message">{AVERTIR_CIVIL}</p>' + self._gestes_commune(compte, "etat-civil", numero)

        def dire(y: Champ) -> str:
            return jour(a.valeurs[y.code]) if y.type == DATE else str(a.valeurs[y.code])

        lignes = "".join(
            f'<tr><th scope="row">{e(y.nom)}</th><td>{e(dire(y))}</td></tr>' for y in r.champs if y.code in a.valeurs
        )
        lignes += f'<tr><th scope="row">Jugement</th><td>{e(a.jugement)}</td></tr>' if a.jugement else ""
        corps += f'<div class="defile"><table class="mots">{lignes}</table></div>'
        mentions = "".join(f"<li>{e(t)}<br><small>Le {jour(j)}, sur {e(ref)}</small></li>" for j, t, ref in a.mentions)
        corps += f"<h2>Mentions en marge</h2>{_liste(mentions)}" if mentions else ""
        n = x.c.etat_civil.delivrances.get(numero, 0)
        corps += f"<p>Copies délivrées : {n}. Chaque lecture de cet acte est notée.</p>"
        return self._page_commune(compte, "Acte d'état civil", corps + _retour("etat-civil"))

    def copie_d_acte(self, compte: str, numero: str, texte: str) -> str:
        corps = f'<p class="message">{AVERTIR_CIVIL}</p>{self._hausser(md(texte))}'
        corps += f"<p>Imprimez cette page si besoin : l'app ne garde pas cette copie.</p><p><a href=\"/commune/etat-civil/{numero}\">Revenir à l'acte</a></p>"
        return self._page_commune(compte, "Copie d'acte", corps)

    # --- Services and letters

    def commune_services(self, compte: str) -> str:
        x = self.g.guichet(compte, "services")
        s, r = x.c.services, x.c.regles.regles_services
        corps = "<h1>Services</h1>" + self._gestes_commune(compte, "services")
        for k, y in r.services.items():
            tranches = next(t for depuis, t in reversed(s.tarifs[k]) if depuis <= x.jour)
            prix = "".join(f"<li>{e(q)} : {e(p)}</li>" for q, p in en_mots(s.comptables, y, tranches).items())
            inscrits = sorted(p for f in s.familles.values() for p in f.inscrits.get(k, ()))
            corps += f"<h2>{e(y.nom)}</h2>{self._gestes_commune(compte, 'services', k)}<ul>{prix}</ul>"
            if not y.reservable:
                venus = s.presences.get((k, x.jour))
                corps += f"<p>{len(inscrits)} inscrits{f', {len(venus)} présents aujourd’hui' if venus is not None else ''}.</p>"
            for (salle, quand), f in sorted(s.reservations.items(), key=lambda z: z[0][1]):
                if salle == k and quand >= x.jour:
                    corps += f"<p>Réservée le {jour(quand)} par {e(x.carnet.familles.get(f, {}).get('nom', f))}.</p>"
        a_effacer = set(s.a_effacer(x.jour))
        lignes = "".join(
            f'<li><a href="/commune/services/{k}">{e(y["nom"])}</a>{" <span class=statut>à effacer</span>" if k in a_effacer else ""}<br><small>{k}</small></li>'
            for k, y in x.carnet.familles.items()
        )
        corps += "<h2>Familles</h2>" + _liste(lignes, "Aucune famille inscrite.")
        return self._page_commune(compte, "Services", corps + _retour())

    def commune_famille(self, compte: str, code: str) -> str:
        x = self.g.ouvrir_en_mairie(compte, "services", code)
        if code not in x.carnet.familles:
            return self.commune_services(compte)
        s, noms = x.c.services, {k: y.nom for k, y in x.c.regles.regles_services.services.items()}
        nom, y = x.carnet.familles[code]["nom"], s.familles.get(code)
        corps = f"<h1>{e(nom)}</h1><p>Dans les comptes, cette famille s'appelle {code}.</p>"
        corps += self._gestes_commune(compte, "services", code)
        q = s.quotient(code, x.jour)
        corps += f"<p>Quotient familial : {q if q is not None else 'inconnu pour cette année, le prix le plus haut est compté'}.</p>"  # fmt: skip
        if y:
            inscrits = "".join(f"<li>{e(p)}, {e(noms[k]).lower()}</li>" for k, qui in y.inscrits.items() for p in sorted(qui))
            corps += f"<h2>Inscriptions</h2><ul>{inscrits}</ul>" if inscrits else ""
            lignes = "".join(
                f"<li>{jour(j)}, {e(noms[k]).lower()} : {s.comptables.ecrire_montant(m)}</li>" for j, k, m in y.lignes
            )
            corps += f"<h2>À facturer</h2><ul>{lignes}</ul>" if lignes else ""
        factures = [f for f in x.c.comptes.factures.values() if f.tiers == code]
        lignes = "".join(f"<li>{f.numero}, {s.comptables.ecrire_montant(f.montant)}{', payée' if not f.reste else ''}</li>" for f in factures)  # fmt: skip
        corps += f"<h2>Factures</h2><ul>{lignes}</ul>" if lignes else ""
        return self._page_commune(compte, nom, corps + _retour("services"))

    def commune_courrier(self, compte: str) -> str:
        x = self.g.guichet(compte, "courrier")
        corps, a_effacer = "<h1>Courrier reçu</h1>" + self._gestes_commune(compte, "courrier"), x.c.courrier.a_effacer(x.jour)
        lettres = x.c.courrier.lettres.values()
        for titre, siennes in (
            ("À traiter", [y for y in lettres if not y.reponse]),
            ("Traité", [y for y in lettres if y.reponse]),
        ):
            lignes = ""
            for y in siennes:
                quand = f", à répondre avant la fin du {jour(y.echeance)}" if y.echeance and not y.reponse else ""
                etat = " <span class=statut>à effacer</span>" if y.numero in a_effacer else ""
                lignes += f"<li><b>{e(y.objet)}</b>{etat}<br><small>{y.numero}, de {e(y.correspondant)}, le {jour(y.arrivee)}, pour {e(y.service)}{quand}</small>{self._gestes_commune(compte, 'courrier', y.numero)}</li>"
            corps += f"<h2>{titre}</h2>{_liste(lignes)}" if lignes else ""
        if not x.c.courrier.lettres:
            corps += "<p>Aucun courrier enregistré.</p>"
        return self._page_commune(compte, "Courrier reçu", corps + _retour())
