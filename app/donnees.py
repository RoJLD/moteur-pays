"""What people can ask about their own data: a copy of it, and that it does not stay longer than said."""

import json
import sqlite3

from app.sauvegarde import SauvegardeImpossible, Sauvegardes
from modules.reglement import Irregularite
from modules.vie_privee.regles import passe

COPIES = 14  # for a group founded before its rules said it


def _par_mois(evenement: dict) -> dict:
    """An event of the payments, whose amounts are named by month, as a file can hold it."""
    return {k: {str(m): x for m, x in v.items()} if isinstance(v, dict) else v for k, v in evenement.items()}


class ActionsDonnees:
    copies: Sauvegardes | None = None  # none in the trial
    alerte: str | None = None

    def changer_nom(self, compte: str, nom: str) -> None:
        self.m.renommer(compte, nom)
        self.m.tracer("nom changé", compte)

    def mes_donnees(self, compte: str) -> str:
        """Everything kept about someone. Other people stay behind their identifiers."""
        if compte not in self.m.personnes():
            raise Irregularite("Compte introuvable")
        m, marque = self.m, f'"{compte}"'
        rang, seulement_moi = m.lecture(compte)
        donnees = {
            "nom": m.personnes()[compte],
            "identifiant": compte,
            "cles_d_acces": [{"creee_le": c["creee_le"], "identifiant": c["id"]} for c in m.cles_de(compte)],
            "sessions_ouvertes_jusqu_a": m.sessions_de(compte),
            "acces": [{"instant": a["instant"], "action": a["genre"], "par": a["par"]} for a in m.acces(compte)],
            "courrier": [
                {
                    "objet": f.objet,
                    "termine": f.clos,
                    "messages": [
                        {"instant": x.instant, "de": "le groupe" if x.du_groupe else "vous", "texte": x.texte} for x in f.messages
                    ],
                }
                for f in self.fils_de(compte)
            ],
            "demandes": [
                {
                    "code": code,
                    "demarche": d.demarche.nom,
                    "etapes": d.evenements,
                    "versements": [_par_mois(x) for x in s.evenements] if (s := self.suivi(code, d)) else [],
                    "subvention": next(iter(self._evenements_de(code, "subvention")[-1:]), None),
                    "fichiers": [x["nom"] for x in m.pieces_de(code)],
                }
                for code, d in self.mes_demandes(compte).items()
            ],
            "impots": self._compte_fiscal(compte)[1].evenements,
            "contrats_de_travail": self.mon_dossier_d_agent(compte),
            "mairie": self.ma_mairie(compte),
            "association": self.mon_adhesion(compte),
            "lectures_de_vos_fiches": self.lectures_sur(compte),
            "dossier_de_sante": self.mon_dossier_sante(compte),
            "assistant": self.mes_travaux_ia(compte),
            "ia_habituelle": m.ia_preferee(compte),
            "boite": {"lu_jusqu_a": rang, "seulement_ce_qui_me_concerne": seulement_moi},
            # Until they are counted. What was answered or voted there is kept apart, and nobody can tell it from the others.
            "scrutins_secrets_en_cours_ou_vous_avez_vote": m.emargements_de(compte),
            "evenements": [
                {k: x[k] for k in ("rang", "instant", "auteur", "genre", "contenu")}
                for x in m.evenements()
                if x["auteur"] == compte or marque in json.dumps(x["contenu"])
            ],
        }
        m.tracer("copie de mes données téléchargée", compte)
        return json.dumps(donnees, ensure_ascii=False, indent=1, default=str)

    def entretenir(self) -> None:
        """Once a day: forget what is old enough, then make a copy. A copy that fails is shown to those who organise."""
        try:
            with self.m.verrou:
                self.purger()
            if self.copies:
                self.copies.faire(self.m, self.copies_gardees())
            self.alerte = None
        except (SauvegardeImpossible, sqlite3.Error) as e:
            self.alerte = f"La sauvegarde du jour a échoué : {e}"

    def copies_gardees(self) -> int:
        return self.etat.vie_privee.sauvegardes if self.etat.vie_privee else COPIES

    def purger(self) -> None:
        """Erase what has been kept long enough. Run every day the app is open."""
        regles, jour = self.etat.vie_privee, self.m.aujourdhui()
        if regles is not None:
            self.m.purger_acces(lambda depart: passe(regles.journal_acces, depart, jour))
            self.m.purger_courrier(lambda clos_le: passe(regles.courrier, clos_le, jour))
            self.purger_demandes()
            self.purger_echanges()
