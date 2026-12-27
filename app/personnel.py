"""The staff in the app: posts, contracts, leave, payslips. The rules and the arithmetic are in `modules/agents`.

A payslip is seen by whoever it is about and by those who hire or pay. Nobody changes their own contract, nor grants their own leave.
"""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from app.chiffrage import Fiche
from app.gestes import Geste, verifier_saisie
from modules.agents.paie import MOIS, RACINE, ReglesPaie, lire_regles_paie
from modules.agents.personnel import ACCORDE, DEMANDE, Conge, Contrat, Personnel, premier, suivant
from modules.registres.champs import DATE, LISTE, NOMBRE, OUI_NON, Champ
from modules.reglement import Irregularite, construire, lire_fiche

PAIES = RACINE / "regles" / "paie"
EMPLOYE = "employe"  # in place of a right: what only the person hired may do
RECRUTER, PAYER, ORDONNER = "engager", "payer", "ordonner"
JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
# What a payslip needs is asked where it belongs: once for the employer, each month, or for the contract, which is all the rest.
DE_L_EMPLOYEUR = {"effectif_50", "effectif_11", "taux_accidents", "taux_centre_gestion", "assurance_chomage", "taux_residence"}
DU_MOIS = ("primes", "frais")
CALCULEES = {"salaire_brut", "part_du_mois", "presence", "mois_payes"}


@dataclass
class Employeur:
    identite: str = ""  # name, address, official number: at the head of each payslip
    donnees: dict[str, float] = field(default_factory=dict)


class EtatPersonnel:
    def __init__(self):
        super().__init__()
        self.paies: dict[str, ReglesPaie] = {}
        self.textes_paies: dict[str, str] = {}
        self.employeur = Employeur()

    def _paie_ouverte(self, c, auteur, jour) -> None:
        self.paies[c["code"]] = construire(ReglesPaie, lire_fiche(Fiche(f"{c['code']}.toml", c["texte"])), c["code"])
        self.textes_paies[c["code"]] = c["texte"]

    def _paie_reglee(self, c, auteur, jour) -> None:
        self.employeur = Employeur(c["identite"], c["donnees"])


def nommer_mois(mois: date) -> str:
    return f"{MOIS[mois.month - 1]} {mois.year}"


def compte_et_nom(personne: str) -> tuple[str, str]:
    """Who a contract is with is kept as `account|name`, the account being empty for someone who has none."""
    compte, _, nom = personne.partition("|")
    return compte, nom


def donnees_de(r: ReglesPaie) -> dict[str, Champ]:
    """What this pay reads and someone must say: the data its rules use, from the lines of the payslip down."""
    loi, vues = r.loi, set()
    suite = [g.montant for g in r.gains.values()] + [c["regle"] for c in r.conditions] + [r.minimum or ""]
    suite += [n or "" for x in r.lignes for n in (x.base, x.agent, x.employeur, x.montant_agent, x.montant_employeur, x.si)]
    while suite:
        if (nom := suite.pop()) in vues:
            continue
        vues.add(nom)
        if nom in loi.regles:
            suite += [m for v in loi.regles[nom].versions for m in re.findall(r"[a-z_][a-z0-9_]*", str(v.contenu))]
    calculees = CALCULEES | {f"brut_{g}" for g in r.gains}
    champs = {}
    for k, d in loi.donnees.items():
        if d.entite == r.personne and k in vues and k not in calculees:
            bool_ = isinstance(d.defaut, bool)
            part = " 0,8 pour 80 %" if k == "temps" else " 0,015 pour 1,5 %" if "en part d" in d.nom else ""
            manque = (
                ""
                if d.defaut is None
                else f"Sans réponse : { ({True: 'oui', False: 'non'}[d.defaut] if bool_ else str(d.defaut).replace('.', ',')) }"
            )
            champs[k] = Champ(
                k,
                d.nom,
                OUI_NON if bool_ else NOMBRE,
                obligatoire=d.defaut is None,
                raison=". ".join(x for x in (part.strip(), manque) if x),
            )
    return champs  # fmt: skip


@dataclass
class Bureau:
    """What a form works on: the staff as a whole, or one contract, post, leave or kind of pay."""

    p: Personnel
    jour: date
    objet: str = ""
    noms: dict[str, str] = field(default_factory=dict)  # accounts that may be tied to a contract
    comptes: object = None  # the books, when the form writes in them

    @property
    def contrat(self) -> Contrat | None:
        code = self.p.conges[self.objet].contrat if self.objet in self.p.conges else self.objet
        return self.p.contrats.get(code)

    @property
    def conge(self) -> Conge | None:
        return self.p.conges.get(self.objet)


def mois_a_payer(p: Personnel) -> date | None:
    """The next month to establish: the earliest one that some contract still waits for."""
    attendus = []
    for c in p.contrats.values():
        faits, r = p.dossiers[c.code].bulletins, p.regles[c.regles]
        mois = suivant(max(faits)) if faits else max(premier(c.debut), r.valable[0])
        if c.fin is None or mois <= c.fin:
            attendus.append(mois)
    return min(attendus, default=None)


def mois_a_compter(p: Personnel) -> date | None:
    """The next month whose payslips are all there, and not in the books yet."""
    faits = {m for d in p.dossiers.values() for m in d.bulletins} - {m for m, _ in p.passees}
    return next((m for m in sorted(faits) if not p.a_payer(m)), None)


# --- Hiring


def _libres(x: Bureau) -> dict[str, str]:
    return {f"{q.nom}, {q.service} ({k})": k for k, q in x.p.postes.items() if q.jusqu_au is None and not x.p.occupant(k, x.jour)}


def _embauche(x: Bureau) -> tuple[Champ, ...]:
    r = x.p.regles.get(x.objet)
    if r is None or (r.postes and not _libres(x)):
        return ()
    poste = (Champ("poste", "Emploi créé par l'assemblée", "choix", choix=tuple(_libres(x))),) if r.postes else ()
    comptes = tuple(x.noms.values())
    return (
        Champ("nom", "Nom et prénom"),
        *((Champ("compte", "Son compte dans le groupe", "choix", choix=comptes, obligatoire=False, raison="Pour voir ses bulletins et demander ses congés ici"),) if comptes else ()),
        Champ("emploi", "Emploi occupé"), *poste,
        Champ("debut", "Premier jour", DATE), Champ("terme", "Dernier jour prévu", DATE, obligatoire=False),
        Champ("jours", "Jours travaillés dans la semaine"),
        *(c for k, c in donnees_de(r).items() if k not in DE_L_EMPLOYEUR and k != "frais"),
    )  # fmt: skip


def _semaine(texte: str) -> tuple[int, ...]:
    mots = re.findall(r"\w+", texte.lower())
    if not mots or set(mots) - set(JOURS):
        raise Irregularite("Écrivez les jours travaillés ainsi : lundi, mardi, jeudi")
    return tuple(sorted({JOURS.index(m) for m in mots}))


def _donnees(x: Bureau, r: ReglesPaie, v: dict) -> dict:
    return {k: v[k] for k in donnees_de(r) if k in v}


def _embaucher(x: Bureau, v: dict, par: str) -> str:
    r = x.p.regles[x.objet]
    compte = next((k for k, nom in x.noms.items() if nom == v.get("compte")), "")
    if "|" in v["nom"]:
        raise Irregularite("Ce nom contient un signe qui ne peut pas être gardé")
    code = x.p.embaucher(
        x.jour, f"{compte}|{v['nom'].strip()}", x.objet, v["emploi"], v["debut"], _donnees(x, r, v), par,
        _libres(x)[v["poste"]] if "poste" in v else None, _semaine(v["jours"]), v.get("terme"),
    )  # fmt: skip
    return f"Le {code.replace('-', ' ')} est ouvert"


def _changement(x: Bureau) -> tuple[Champ, ...]:
    if x.contrat is None or x.contrat.fin:
        return ()
    champs = donnees_de(x.p.regles[x.contrat.regles])
    return Champ("mois", "À partir du mois de", DATE, raison="N'importe quel jour de ce mois"), *(c for k, c in champs.items() if k not in DE_L_EMPLOYEUR and k != "frais")  # fmt: skip


def _changer(x: Bureau, v: dict, par: str) -> None:
    avant = x.contrat.au(premier(v["mois"]))
    donnees = {k: y for k, y in _donnees(x, x.p.regles[x.contrat.regles], v).items() if avant.get(k) != y}
    if not donnees:
        raise Irregularite("Rien n'est changé")
    x.p.modifier(x.jour, x.contrat.code, v["mois"], donnees, par)


def _periode(x: Bureau) -> tuple[Champ, ...]:
    return (Champ("debut", "Premier jour", DATE), Champ("fin", "Dernier jour", DATE)) if x.contrat and not x.contrat.fin else ()


def _demander_conge(x: Bureau, v: dict, par: str) -> str:
    code = x.p.demander_conge(x.jour, x.contrat.code, v["debut"], v["fin"], par)
    return f"Votre demande compte {x.p.conges[code].jours.normalize():f} jours de congé"


# --- Paying


def _paie(x: Bureau) -> tuple[Champ, ...]:
    mois = mois_a_payer(x.p)
    if mois is None or mois > x.jour:
        return ()
    ligne = (
        Champ("contrat", "Contrat", "choix", choix=tuple(_a_payer(x, mois))),
        Champ("primes", "Primes du mois, si elles changent", NOMBRE, obligatoire=False),
        Champ("frais", "Frais remboursés", NOMBRE, obligatoire=False, minimum=0),
        Champ("taux", "Taux d'impôt transmis pour cette personne, en %", NOMBRE, obligatoire=False, minimum=0),
    )
    return (Champ("variables", "Bulletin", LISTE, champs=ligne, obligatoire=False, raison="Pour qui a une prime, des frais ou un taux d'impôt personnel ce mois-ci"),)  # fmt: skip


def _a_payer(x: Bureau, mois: date) -> dict[str, str]:
    return {f"{compte_et_nom(x.p.contrats[c].personne)[1]} ({c})": c for c in x.p.a_payer(mois)}


def _du_mois(x: Bureau, v: dict, soi: str) -> tuple[date, dict, dict]:
    mois, variables, taux = mois_a_payer(x.p), {}, {}
    contrats = _a_payer(x, mois)
    for y in v.get("variables", ()):
        c = contrats[y["contrat"]]
        if c in variables:
            raise Irregularite("Une seule ligne par contrat")
        if compte_et_nom(x.p.contrats[c].personne)[0] == soi:
            raise Irregularite("Personne ne fixe ses propres primes ni ses propres frais")
        variables[c] = {k: y[k] for k in DU_MOIS if k in y}
        if "taux" in y:
            taux[c] = str(y["taux"])
    return mois, variables, taux


def essayer_paie(x: Bureau, v: dict, soi: str) -> tuple[date, dict[str, dict]]:
    """The payslips of the month as they would be."""
    mois, variables, taux = _du_mois(x, v, soi)
    return mois, {c: x.p.preparer(c, mois, variables.get(c), taux.get(c)) for c in x.p.a_payer(mois)}


def _payer(x: Bureau, v: dict, par: str) -> str:
    mois, variables, taux = _du_mois(x, v, par)
    faits = x.p.payer(x.jour, mois, par, variables, taux)
    return f"{len(faits)} bulletins sont établis pour {nommer_mois(mois)}" if len(faits) > 1 else f"Le bulletin est établi pour {nommer_mois(mois)}"  # fmt: skip


def _comptes(x: Bureau) -> tuple[Champ, ...]:
    mois = mois_a_compter(x.p)
    return (Champ("certain", f"Demander le paiement des salaires et des cotisations de {nommer_mois(mois)}", OUI_NON),) if mois else ()  # fmt: skip


def _compter(x: Bureau, v: dict, par: str) -> str:
    if not v["certain"]:
        raise Irregularite("Rien n'est fait tant que vous répondez non")
    factures = x.p.comptabiliser(x.comptes, mois_a_compter(x.p), x.jour, par)
    return f"{len(factures)} sommes attendent d'être payées, dans les comptes"


def _efface(x: Bureau) -> tuple[Champ, ...]:
    return (Champ("certain", "Effacer ce dossier pour toujours", OUI_NON),) if x.objet in x.p.a_effacer(x.jour) else ()


def _effacer(x: Bureau, v: dict, par: str) -> None:
    if not v["certain"]:
        raise Irregularite("Rien n'est fait tant que vous répondez non")
    x.p.effacer(x.jour, x.objet, par)


def _reponse(x: Bureau) -> tuple[Champ, ...]:
    if not x.conge or x.conge.etat != DEMANDE:
        return ()
    return Champ("accorde", "Accorder ce congé", OUI_NON), Champ("motif", "Pourquoi, en cas de refus", obligatoire=False)


GESTES_PERSONNEL = {
    "paie": Geste("Établir la paie", PAYER, _paie, _payer, "Un bulletin établi ne change plus : une erreur se corrige sur le suivant.", True),
    "comptes": Geste("Mettre la paie dans les comptes", ORDONNER, _comptes, _compter, "Les comptes ne reçoivent que des totaux, jamais un nom.", True),
    "emploi": Geste("Créer un emploi", RECRUTER, lambda x: (Champ("nom", "Emploi"), Champ("service", "Service", obligatoire=False), Champ("acte", "Décision qui le crée"), Champ("depuis", "À partir du", DATE)) if any(r.postes for r in x.p.regles.values()) else (), lambda x, v, par: x.p.creer_poste(x.jour, v["nom"], v.get("service", ""), v["acte"], par, v["depuis"]) and None, depart=lambda x: {"depuis": x.jour}),
}  # fmt: skip
GESTES_REGLES = {"embauche": Geste("Recruter quelqu'un", RECRUTER, _embauche, _embaucher, "Son salaire et sa situation ne sont vus que par cette personne et par celles qui recrutent ou paient.", True, lambda x: {"jours": ", ".join(JOURS[:5]), "debut": x.jour})}  # fmt: skip
GESTES_EMPLOI = {"suppression": Geste("Supprimer cet emploi", RECRUTER, lambda x: (Champ("acte", "Décision qui le supprime"),) if x.objet in _libres(x).values() else (), lambda x, v, par: x.p.supprimer_poste(x.jour, x.objet, v["acte"], par))}  # fmt: skip
GESTES_CONTRAT = {
    "conge": Geste("Demander un congé", EMPLOYE, lambda x: _periode(x) if x.contrat and x.p.regles[x.contrat.regles].conges else (), _demander_conge, courante=True),
    "changement": Geste("Changer le contrat", RECRUTER, _changement, _changer, "Changez ce qui doit l'être, et laissez le reste.", depart=lambda x: x.contrat.au(premier(x.jour)) | {"mois": x.jour}),
    "absence": Geste("Noter une absence non payée", RECRUTER, _periode, lambda x, v, par: x.p.absence(x.jour, x.objet, v["debut"], v["fin"], par), "La raison n'est pas demandée, et ne doit être écrite nulle part ici."),
    "depart": Geste("Terminer le contrat", RECRUTER, lambda x: (Champ("fin", "Dernier jour travaillé", DATE), Champ("motif", "Pourquoi")) if x.contrat and not x.contrat.fin else (), lambda x, v, par: x.p.terminer(x.jour, x.objet, v["fin"], v["motif"], par)),
    "effacement": Geste("Effacer ce dossier", RECRUTER, _efface, _effacer, "Le délai pendant lequel il fallait le garder est passé."),
}  # fmt: skip
GESTES_CONGE = {"reponse": Geste("Répondre", RECRUTER, _reponse, lambda x, v, par: x.p.repondre_conge(x.jour, x.objet, v["accorde"], par, v.get("motif", "")), courante=True)}  # fmt: skip
GENRES = (("contrat-", GESTES_CONTRAT), ("conge-", GESTES_CONGE), ("emploi-", GESTES_EMPLOI))


def gestes_de(objet: str) -> dict[str, Geste]:
    if not objet:
        return GESTES_PERSONNEL
    return next((g for debut, g in GENRES if re.fullmatch(re.escape(debut) + r"\d+", objet)), GESTES_REGLES)


def _reglage(etat: EtatPersonnel) -> dict[str, Champ]:
    return {k: c for r in etat.paies.values() for k, c in donnees_de(r).items() if k in DE_L_EMPLOYEUR}


REGLER = Geste(
    "Dire qui emploie", "organiser",
    lambda etat: (Champ("identite", "Nom, adresse et numéro officiel, comme sur un bulletin"), *_reglage(etat).values()) if etat.paies else (),
    lambda etat, v, par: None, depart=lambda etat: etat.employeur.donnees | {"identite": etat.employeur.identite},
)  # fmt: skip


class ActionsPersonnel:
    def paies_possibles(self) -> dict[str, str]:
        """Rules not taken yet, or whose file has changed since, as with the rates of a new year."""
        connus, possibles = self.etat.textes_paies, {}
        for f in sorted(PAIES.glob("*.toml")):
            r = lire_regles_paie(f)
            if connus.get(f.stem) != f.read_text(encoding="utf-8") and self._paie_convient(r):
                possibles[f.stem] = r.nom + (", nouveaux taux" if f.stem in connus else "")
        return possibles

    def _paie_convient(self, r: ReglesPaie) -> bool:
        """Whether it goes with the books, and with the other kinds of pay: what is said of the employer is the same for all."""
        if self.etat.regles_comptables is None:
            return False
        comptes = {*r.comptes.values(), *(g.compte for g in r.gains.values()), *(o.compte for o in r.organismes.values())}
        couples = [y for x in self.etat.paies.values() for y in ((r, x), (x, r))]
        ensemble = all(DE_L_EMPLOYEUR & set(donnees_de(a)) <= set(b.loi.donnees) for a, b in couples)
        return ensemble and all(self._compte_existe(c) for c in comptes)

    def ouvrir_paie(self, qui: str, code: str) -> None:
        self._exiger(qui, "organiser")
        if self.etat.regles_comptables is None:
            raise Irregularite("Ce groupe n'a pas de comptes : la paie s'y inscrit")
        if code not in self.paies_possibles():
            raise Irregularite("Choisissez une paie dans la liste")
        self._noter(qui, "paie.ouverte", code=code, texte=(PAIES / f"{code}.toml").read_text(encoding="utf-8"))

    def _compte_existe(self, compte: str) -> bool:
        return any(compte.startswith(c) for c in self.etat.regles_comptables.comptes)

    def regler_paie(self, qui: str, valeurs: dict) -> None:
        self._exiger(qui, "organiser")
        v = verifier_saisie(REGLER.champs(self.etat), valeurs)
        self._noter(qui, "paie.reglee", identite=v.pop("identite"), donnees=v)

    # --- Who sees and does what

    def _personnel(self) -> Personnel:
        if not self.etat.paies:
            raise Irregularite("Ce groupe ne tient pas de paie")
        return self._relire_journal("personnel", Personnel(self.etat.paies, self.etat.employeur.donnees))

    def tient_le_personnel(self, qui: str) -> bool:
        return any(self.peut(qui, d) for d in (RECRUTER, PAYER, ORDONNER))

    def mes_contrats(self, qui: str, p: Personnel | None = None) -> list[str]:
        if not self.etat.paies:
            return []
        p = p or self._personnel()
        return [k for k, c in p.contrats.items() if compte_et_nom(c.personne)[0] == qui]

    def personnel(self, qui: str, objet: str = "", comptes=None) -> Bureau:
        """The staff, or one thing of it, for whoever may see it."""
        self._exiger(qui, "lire")
        p = self._personnel()
        noms = {k: nom for k, nom in self.m.personnes().items() if k not in {qui, self._par}}
        x = Bureau(p, self.m.aujourdhui(), objet, noms, comptes)
        sien = x.contrat is not None and x.contrat.code in self.mes_contrats(qui, p)
        connu = not objet or objet in {**p.contrats, **p.conges, **p.postes, **p.regles}
        if not connu or not (sien or self.tient_le_personnel(qui) or (not objet and self.mes_contrats(qui, p))):
            raise Irregularite("Introuvable, ou votre rôle ne le permet pas")
        return x

    def ouvrir_contrat(self, qui: str, objet: str) -> Bureau:
        x = self.personnel(qui, objet)
        if x.contrat is None:
            raise Irregularite("Contrat introuvable")
        if (compte := compte_et_nom(x.contrat.personne)[0]) != qui:
            self.m.tracer(f"{x.contrat.code} ouvert", compte or None, self._par or qui)
        return x

    def gestes_personnel(self, qui: str, x: Bureau) -> dict[str, Geste]:
        compte = compte_et_nom(x.contrat.personne)[0] if x.contrat else None
        sien = bool(compte) and compte in {qui, self._par}

        def permis(f: Geste) -> bool:
            if f.droit == EMPLOYE:  # someone without an account asks through those who hire
                return sien or (compte == "" and self.peut(qui, RECRUTER))
            return self.peut(qui, f.droit) and not sien

        return {k: f for k, f in gestes_de(x.objet).items() if permis(f) and f.champs(x)}

    def agir_personnel(self, qui: str, objet: str, acte: str, valeurs: dict) -> str | None:
        with self._livre_ouvert(qui) as comptes:
            x = self.personnel(qui, objet, comptes)
            with self._journal_ouvert(qui, "personnel", x.p):
                f = self.gestes_personnel(qui, x).get(acte)
                if f is None:
                    raise Irregularite("Votre rôle ne le permet pas, ou il n'y a rien à faire ici pour l'instant")
                return f.faire(x, verifier_saisie(f.champs(x), valeurs), self._par or qui)

    def essayer_la_paie(self, qui: str, valeurs: dict) -> tuple[date, dict[str, dict]]:
        self._exiger(qui, PAYER)
        x = self.personnel(qui)
        return essayer_paie(x, verifier_saisie(_paie(x), valeurs), self._par or qui)

    def solde_conges(self, x: Bureau) -> Decimal | None:
        c = x.contrat
        if x.p.regles[c.regles].conges is None or not c.actif(x.jour):
            return None
        return x.p.solde_conges(c.code, x.jour)

    def attentes_personnel(self, personne: str) -> list[tuple[str, str, date | None]]:
        if not self.etat.paies:
            return []
        p, jour, lien = self._personnel(), self.m.aujourdhui(), "/personnel"
        attentes = [(quoi, lien, quand) for quand, quoi in p.a_faire(jour)] if self.tient_le_personnel(personne) else []
        for c in p.conges.values():
            if c.etat == ACCORDE and c.contrat in self.mes_contrats(personne, p) and jour <= c.debut <= jour + timedelta(days=30):
                attentes.append(
                    (f"Votre congé est accordé, du {c.debut:%d/%m/%Y} au {c.fin:%d/%m/%Y}", f"/personnel/{c.contrat}", None)
                )
        return attentes

    def mon_dossier_d_agent(self, qui: str) -> list[dict]:
        """What the staff journal holds about someone, for the copy of their data."""
        if not (siens := self.mes_contrats(qui)):
            return []
        p = self._personnel()
        return [{"jour": e["jour"], "genre": e["genre"], "contrat": e["code"], "contenu": p.contenus.get(e["rang"])} for e in p.journal if e["code"] in siens]  # fmt: skip
