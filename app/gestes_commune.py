"""What one may do in the town hall: for each desk, its forms and what they do. The rules are in `modules/commune`."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date
from fractions import Fraction

from app.abonnements import GESTES_ABONNE, Abonnes, copier_service, gestes_abonnements, services_proposes
from app.biens import GESTES_BIEN, GESTES_BIENS, INVENTORIER, Reserve
from app.comptes import FORMES, MOTIF, lignes_budget, montant_exact, postes_budget, un_choix
from app.gestes import Geste
from app.personnel import DE_L_EMPLOYEUR, GESTES_REGLES, RECRUTER, Bureau, donnees_de, du_mois, essayer_paie, gestes_de
from app.urbanisme import LIEUX, Terrains, copier_lieu, gestes_urbanisme
from modules.agents.journal import Journal
from modules.commune.commune import (
    BUDGET,
    COMPTE_RENDU,
    COMPTES,
    DELEGATIONS,
    DELIBERATION,
    DISCUSSION,
    ELECTION_ADJOINTS,
    ELECTION_MAIRE,
    ELECTIONS,
    EMPLOIS,
    MODIFICATION,
    SANS_VOTE,
    SUBVENTION,
    TARIFS,
    Commune,
    Reunion,
)
from modules.commune.regles import PAIE
from modules.deliberation.assemblees import Seance
from modules.deliberation.votes import ABSTENTION, CONTRE, POUR
from modules.registres.champs import CHOIX, DATE, LISTE, NOMBRE, OUI_NON, Champ
from modules.reglement import Irregularite

RETRAIT, PRESENT, ABSENT = "se retire", "Présent", "Absent"
TOURS = ("tour_1", "tour_2", "tour_3")


class Carnet(Journal):
    """What the town hall needs beside its registers: the agenda being prepared, and the names of the families it bills by code."""

    GESTES = {"carnet": "tenir le carnet de la mairie"}  # noqa: RUF012

    def __init__(self):
        super().__init__()
        self.points: dict[str, dict] = {}
        self.familles: dict[str, dict] = {}
        self.plus: dict[str, Journal] = {}  # the desks opened later, each a journal of its own

    def _nouveau(self, prefixe: str) -> str:
        return f"{prefixe}-{1 + len({e['code'] for e in self.journal if e['code'].startswith(prefixe + '-')})}"

    def ajouter_point(self, jour: date, point: dict, par: str) -> str:
        numero = self._nouveau("point")
        self._noter("carnet", "point", numero, jour, par, point=point)
        return numero

    def _a_point(self, numero: str, c: dict, jour: date) -> None:
        self.points[numero] = c["point"]

    def ouvrir_famille(self, jour: date, nom: str, compte: str, par: str) -> str:
        numero = self._nouveau("famille")
        self._noter("carnet", "famille", numero, jour, par, nom=nom, compte=compte)
        return numero

    def _a_famille(self, numero: str, c: dict, jour: date) -> None:
        self.familles[numero] = c

    def oublier(self, jour: date, numero: str, par: str) -> None:
        self._oublier("carnet", numero, jour, par)

    def _a_effacement(self, numero: str, c: dict, jour: date) -> None:
        self.points.pop(numero, None)
        self.familles.pop(numero, None)


@dataclass
class Guichet:
    """What a form works on: the town hall as a whole, or one thing of it."""

    c: Commune
    carnet: Carnet
    jour: date
    qui: str
    objet: str = ""
    noms: dict[str, str] = field(default_factory=dict)  # accounts of the group
    identite: str = ""
    pour: str = ""  # the account in whose name this is asked, when it is not `qui`
    noter: list[tuple[str, dict]] = field(default_factory=list)  # events for the chain of the group

    def compte(self, nom: str | None) -> str:
        return next((k for k, x in self.noms.items() if x == nom), "")

    @property
    def terrains(self) -> Terrains:
        return self.carnet.plus["urbanisme"]

    @property
    def abonnes(self) -> Abonnes:
        return self.carnet.plus["abonnements"]

    @property
    def qui_agit(self) -> str:
        return self.pour or self.qui

    @property
    def elus(self) -> dict[str, str]:
        """What is shown for each councillor to their code. Two may share a name."""
        return self.nommes(self.c.conseil(self.jour))

    def nommes(self, codes: list[str]) -> dict[str, str]:
        fois = Counter(self.c.nom(k) for k in codes)
        return {self.c.nom(k) if fois[self.c.nom(k)] == 1 else f"{self.c.nom(k)}, {rang}": k for rang, k in enumerate(codes, 1)}

    @property
    def bureau(self) -> Bureau:
        autres = {k: nom for k, nom in self.noms.items() if k != self.qui}
        return Bureau(self.c.personnel, self.jour, self.objet, autres, self.c.comptes)

    @property
    def reserve(self) -> Reserve:
        return Reserve(self.c.patrimoine, self.c.comptes, self.jour, self.objet)

    @property
    def reunion(self) -> Reunion | None:
        return self.c.etat.reunions.get(self.objet)

    def famille(self, texte: str) -> str:
        return texte.rpartition("(")[2].rstrip(")")

    @property
    def familles(self) -> tuple[str, ...]:
        return tuple(f"{x['nom']} ({k})" for k, x in self.carnet.familles.items())


def _certain(titre: str) -> tuple[Champ, ...]:
    return (Champ("certain", titre, OUI_NON),)


def _exiger_oui(v: dict) -> None:
    if not v["certain"]:
        raise Irregularite("Rien n'est fait tant que vous répondez non")


# --- The council


def _un_elu(x: Guichet) -> tuple[Champ, ...]:
    return (
        Champ("nom", "Nom et prénom"),
        Champ("naissance", "Date de naissance", DATE, raison="L'âge départage une égalité, et le plus âgé préside avant l'élection"),
        *un_choix("compte", "Son compte dans le groupe", tuple(x.noms.values()), obligatoire=False),
    )  # fmt: skip


def _installation(x: Guichet) -> tuple[Champ, ...]:
    if any(r.pv is None for r in x.c.etat.reunions.values()):
        return ()
    elus = Champ("elus", "Membre du conseil", LISTE, champs=_un_elu(x), raison=f"{x.c.regles.sieges} au plus")
    if x.c.etat.installe_le:
        return (elus,)
    agents = tuple(
        Champ(f"agent_{k}", f.nom, CHOIX, choix=tuple(x.noms.values()), obligatoire=k == "secretariat")
        for k, f in x.c.regles.fonctions.items()
        if not f.elue and x.noms
    )
    return (elus, *agents)


def _un_code(x: Guichet, v: dict, pris: set[str]) -> str:
    if compte := x.compte(v.get("compte")):
        return compte
    rang = 1 + sum(k.startswith("elu-") for k in {*x.c.etat.elus, *pris})
    return f"elu-{rang}"


def _installer(x: Guichet, v: dict, par: str) -> str:
    elus: dict[str, tuple[str, date]] = {}
    for y in v["elus"]:
        k = _un_code(x, y, set(elus))
        if k in elus:
            raise Irregularite("Deux élus ne peuvent pas avoir le même compte")
        elus[k] = (y["nom"].strip(), y["naissance"])
    agents = {k.removeprefix("agent_"): [x.compte(y)] for k, y in v.items() if k.startswith("agent_")}
    x.c.installer(x.jour, elus, par, agents or None)
    return "Le conseil est installé. Il peut être convoqué pour élire le maire"


def _cessation(x: Guichet) -> tuple[Champ, ...]:
    if not x.elus:
        return ()
    suivant = tuple(replace(c, code=f"suivant_{c.code}", obligatoire=False, nom=f"Qui prend le siège : {c.nom.lower()}") for c in _un_elu(x))  # fmt: skip
    return (*un_choix("elu", "Qui quitte le conseil", tuple(x.elus)), MOTIF, *suivant)


def _cesser(x: Guichet, v: dict, par: str) -> None:
    suivant = {k.removeprefix("suivant_"): y for k, y in v.items() if k.startswith("suivant_")}
    if suivant and not {"nom", "naissance"} <= set(suivant):
        raise Irregularite("Pour la personne qui prend le siège, il faut le nom et la date de naissance")
    neuf = (_un_code(x, suivant, set()), suivant["nom"].strip(), suivant["naissance"]) if suivant else None
    x.c.cesser(x.jour, x.elus[v["elu"]], v["motif"], par, neuf)


def _fonctions(x: Guichet) -> dict[str, str]:
    return {f.nom: k for k, f in x.c.regles.fonctions.items() if not f.elue}


def _habiliter(x: Guichet, v: dict, par: str) -> None:
    x.c.habiliter(x.jour, x.compte(v["compte"]), _fonctions(x)[v["fonction"]], par, retirer=v["sens"] == "Retirer")


def _habilitation(x: Guichet) -> tuple[Champ, ...]:
    noms = un_choix("compte", "Personne", tuple(x.noms.values()))
    return (Champ("sens", "Que faire", CHOIX, choix=("Confier", "Retirer")), *un_choix("fonction", "Fonction", tuple(_fonctions(x))), *noms) if noms else ()  # fmt: skip


# --- The agenda

OBJET = Champ("objet", "Objet, tel que l'ordre du jour le dira")


def _retraits(x: Guichet) -> Champ:
    ligne = un_choix("elu", "Membre du conseil", tuple(x.elus))
    return Champ(
        "retraits",
        "Qui a un intérêt dans l'affaire",
        LISTE,
        champs=ligne,
        obligatoire=False,
        raison="Cette personne ne pourra pas voter",
    )


def _annee(x: Guichet) -> Champ:
    return Champ("annee", "Année", NOMBRE)


def _paragraphes(texte: str) -> list[str]:
    return [" ".join(y.split()) for y in texte.replace("\r\n", "\n").split("\n\n") if y.strip()]


def _budget(x: Guichet, v: dict) -> dict:
    point = {"annee": _entier(v["annee"]), "lignes": [[*y[:2], str(y[2])] for y in lignes_budget(x.c.comptes, v)]}
    if v.get("delegation"):
        point["delegation"] = str(Fraction(str(v["delegation"])) / 100)
    return point


def _entier(v: float) -> int:
    if v != int(v):
        raise Irregularite("Écrivez un nombre entier")
    return int(v)


def _accordees(x: Guichet, v: dict) -> dict:
    codes = {d.nom: k for k, d in x.c.regles.delegations.items()}
    return {
        "accordees": {codes[y["pouvoir"]]: _exact(x, y["plafond"]) if "plafond" in y else None for y in v.get("pouvoirs", ())}
    }


def _exact(x: Guichet, valeur: float) -> str:
    return str(montant_exact(x.c.comptes, valeur))


def _les_retraits(x: Guichet, v: dict) -> dict:
    return {"retraits": sorted({x.elus[y["elu"]] for y in v["retraits"]})} if v.get("retraits") else {}


@dataclass(frozen=True)
class Sujet:
    titre: str
    champs: Callable[[Guichet], tuple[Champ, ...]]
    lire: Callable[[Guichet, dict], dict] = lambda x, v: {}
    objet: str = ""
    aide: str = ""


def _services(x: Guichet, reservable: bool | None = None) -> dict[str, str]:
    connus = x.c.regles.regles_services.services.items()
    return {s.nom: k for k, s in connus if reservable is None or s.reservable == reservable}


def _tarif(x: Guichet, v: dict) -> dict:
    tranches = [[_entier(y["seuil"]), _exact(x, y["prix"])] for y in v["tranches"]]
    if tranches[0][0] != 0 or [s for s, _ in tranches] != sorted({s for s, _ in tranches}):
        raise Irregularite("La première tranche part de 0, et chacune part de plus haut que la précédente")
    return {"service": _services(x)[v["service"]], "depuis": v["depuis"].isoformat(), "tranches": tranches}


SUJETS = {
    DELIBERATION: Sujet("Une délibération", lambda x: (Champ("texte", "Texte soumis au vote", raison="Séparez les articles par une ligne vide"), _retraits(x)), lambda x, v: {"texte": _paragraphes(v["texte"])} | _les_retraits(x, v)),
    BUDGET: Sujet("Le budget d'une année", lambda x: (_annee(x), *postes_budget(x.c.comptes), Champ("delegation", "Part que le maire peut déplacer seul entre chapitres, en %", NOMBRE, minimum=0, obligatoire=False)), _budget, "Budget de l'année", "L'année doit suivre celles déjà ouvertes dans les comptes."),
    MODIFICATION: Sujet("Une modification du budget", lambda x: (_annee(x), *postes_budget(x.c.comptes, True)), _budget, "Modification du budget", "Des écarts : 200 ajoute, −200 retire."),
    COMPTES: Sujet("Les comptes d'une année finie", lambda x: (_annee(x),), lambda x, v: {"annee": _entier(v["annee"])}, "Approbation des comptes et affectation du résultat", "Le maire se retire pendant ce vote."),
    EMPLOIS: Sujet("La création d'emplois", lambda x: (Champ("emplois", "Emploi", LISTE, champs=(Champ("nom", "Emploi"), Champ("service", "Service"), Champ("depuis", "À partir du", DATE))),), lambda x, v: {"emplois": [y | {"depuis": y["depuis"].isoformat()} for y in v["emplois"]]}, "Création d'emplois"),
    TARIFS: Sujet("Les tarifs d'un service", lambda x: (*un_choix("service", "Service", tuple(_services(x))), Champ("depuis", "À partir du", DATE), Champ("tranches", "Tranche", LISTE, champs=(Champ("seuil", "À partir d'un quotient familial de", NOMBRE, minimum=0), Champ("prix", "Prix", NOMBRE, minimum=0)))), _tarif),
    SUBVENTION: Sujet("Une subvention", lambda x: (Champ("tiers", "À qui"), Champ("montant", "Montant", NOMBRE, minimum=0), _retraits(x)), lambda x, v: {"tiers": v["tiers"], "montant": _exact(x, v["montant"])} | _les_retraits(x, v)),
    DELEGATIONS: Sujet("Ce que le maire peut décider seul", lambda x: (Champ("pouvoirs", "Pouvoir", LISTE, obligatoire=False, champs=(*un_choix("pouvoir", "Pouvoir confié", tuple(d.nom for d in x.c.regles.delegations.values())), Champ("plafond", "Jusqu'à quel montant", NOMBRE, minimum=0, obligatoire=False)), raison="Cette liste remplace la précédente"),), _accordees, "Délégations du conseil au maire"),
    ELECTION_MAIRE: Sujet("L'élection du maire", lambda x: (), objet="Élection du maire"),
    ELECTION_ADJOINTS: Sujet("L'élection des adjoints", lambda x: (Champ("nombre", "Combien d'adjoints", NOMBRE, minimum=1, raison=f"{x.c.regles.adjoints_max} au plus"),), lambda x, v: {"nombre": _entier(v["nombre"])}, "Élection des adjoints"),
    COMPTE_RENDU: Sujet("Ce que le maire a décidé par délégation", lambda x: (), objet="Compte rendu des décisions du maire", aide="Le conseil en est informé, sans vote."),
    DISCUSSION: Sujet("Une discussion sans vote", lambda x: ()),
}  # fmt: skip


def _proposer_point(genre: str) -> Callable:
    s = SUJETS[genre]

    def faire(x: Guichet, v: dict, par: str) -> str:
        point = {"genre": genre, "objet": v["objet"], **s.lire(x, v)}
        x.c._verifier_point(point | {"code": "essai"})
        if genre != COMPTES:
            x.c.texte(point | {"code": "essai"})  # refuses what cannot even be written down
        x.carnet.ajouter_point(x.jour, point, par)
        return "Le point est à l'ordre du jour en préparation"

    return faire


def _gestes_points() -> dict[str, Geste]:
    return {
        f"point-{genre.replace('_', '-')}": Geste(s.titre, "conseil", lambda x, s=s: (OBJET, *s.champs(x)) if x.elus else (), _proposer_point(genre), s.aide, depart=lambda x, s=s: {"objet": s.objet})
        for genre, s in SUJETS.items()
    }  # fmt: skip


def sans_quorum(c: Commune) -> date | None:
    """The day of the last sitting, when too few came."""
    tenues = [r for r in c.etat.reunions.values() if r.pv]
    derniere = max(tenues, key=lambda r: r.seance, default=None)
    if derniere is None or any(p["votes"] or p["regle"] is None for p in derniere.pv["points"]):
        return None
    return derniere.seance


def _convocation(x: Guichet) -> tuple[Champ, ...]:
    if not x.carnet.points:
        return ()
    raison = "Tenue faute de quorum la fois d'avant, cette séance pourra voter quel que soit le nombre de présents" if sans_quorum(x.c) else ""  # fmt: skip
    urgence = Champ("urgence", "Pourquoi c'est urgent", obligatoire=False, raison="À remplir seulement pour raccourcir le délai. Le conseil devra d'abord l'accepter")  # fmt: skip
    return Champ("seance", "Jour de la séance", DATE, raison=raison), urgence


def _convoquer(x: Guichet, v: dict, par: str) -> str:
    points = [p | {"code": k} for k, p in x.carnet.points.items()]
    numero = x.c.convoquer(x.jour, v["seance"], points, par, sans_quorum(x.c), v.get("urgence"))
    for k in list(x.carnet.points):
        x.carnet.oublier(x.jour, k, par)
    pour = [k for k in x.c.conseil(v["seance"]) if k in x.noms]
    x.noter.append(("commune.convoquee", {"code": numero, "seance": v["seance"].isoformat(), "pour": pour}))
    return "Le conseil est convoqué. L'app prévient les élus qui y ont un compte, les autres sont à prévenir par vos soins"


# --- The sitting, written down once it is over


def _presences(x: Guichet) -> dict[str, dict[str, str]]:
    noms = x.nommes(x.c.conseil(x.reunion.seance))
    return {
        k: {PRESENT: "", ABSENT: ""} | {f"Absent, vote confié à {n}": p for n, p in noms.items() if p != k} for k in noms.values()
    }


def _rang(x: Guichet) -> dict[str, str]:
    return {f"presence_{i}": k for i, k in enumerate(x.c.conseil(x.reunion.seance), 1)}


def _voix(champ: str, titre: str, noms: tuple[str, ...], retrait: str = "") -> Champ:
    ligne = (
        Champ("elu", "Membre du conseil", CHOIX, choix=noms),
        Champ("choix", "Vote", CHOIX, choix=(CONTRE, ABSTENTION, RETRAIT)),
    )
    return Champ(champ, titre, LISTE, champs=ligne, obligatoire=False, raison="Les autres ont voté pour" + retrait)


def _suffrages(avant: Champ) -> tuple[Champ, ...]:
    return (avant, *(Champ(t, f"Voix au tour {n}", NOMBRE, minimum=0, obligatoire=False) for n, t in enumerate(TOURS, 1)))


def _tenue(x: Guichet) -> tuple[Champ, ...]:
    r = x.reunion
    if r is None or r.pv or r.seance > x.jour:
        return ()
    noms, champs = tuple(x.nommes(x.c.conseil(r.seance))), []
    for champ, k in _rang(x).items():
        champs.append(Champ(champ, x.c.nom(k), CHOIX, choix=tuple(_presences(x)[k])))
    if r.urgence:
        champs.append(_voix("urgence", "Accepter l'urgence", noms))
    for n, p in enumerate(r.points, 1):
        titre = f"{n}. {p['objet']}"
        if p["genre"] == ELECTION_MAIRE:
            ligne = _suffrages(Champ("elu", "Candidat ou candidate", CHOIX, choix=noms))
            champs.append(Champ(f"vote_{n}", titre, LISTE, champs=ligne, raison="Une ligne pour chaque candidature. Les voix qui manquent sont des votes blancs"))  # fmt: skip
        elif p["genre"] == ELECTION_ADJOINTS:
            membres = (Champ(f"adjoint_{i}", f"Nom {i} de la liste", CHOIX, choix=noms) for i in range(1, p["nombre"] + 1))
            ligne = (*membres, *_suffrages(Champ("liste", "Nom de la liste")))
            champs.append(Champ(f"vote_{n}", titre, LISTE, champs=ligne, raison="Une ligne pour chaque liste. Les voix qui manquent sont des votes blancs"))  # fmt: skip
        elif p["genre"] not in SANS_VOTE:
            a_l_ecart = [x.c.nom(k) for k in p.get("retraits", ())]
            retrait = f". Doivent se retirer : {', '.join(a_l_ecart)}" if a_l_ecart else ". Le maire se retire d'office" if p["genre"] == COMPTES else ""  # fmt: skip
            champs.append(_voix(f"vote_{n}", titre, noms, retrait))
    return tuple(champs)


def _depart_tenue(x: Guichet) -> dict:
    return dict.fromkeys(_rang(x), PRESENT) if x.reunion else {}


def _bulletins(x: Guichet, s: Seance, lignes, retraits: tuple[str, ...] = ()) -> tuple[dict[str, str], list[str]]:
    noms, choix = x.nommes(x.c.conseil(x.reunion.seance)), {}
    for y in lignes or ():
        if (k := noms[y["elu"]]) in choix:
            raise Irregularite(f"{y['elu']} : un seul vote par point")
        choix[k] = y["choix"]
    votants = [m for m in s.membres if m in s.presents or m in s.pouvoirs]
    if absents := set(choix) - set(votants):
        raise Irregularite(f"Ne peuvent pas voter, absents sans pouvoir : {', '.join(sorted(x.c.nom(k) for k in absents))}")
    deports = [m for m in votants if choix.get(m) == RETRAIT or m in retraits]
    return {m: choix.get(m, POUR) for m in votants if m not in deports}, deports


def _elire(x: Guichet, s: Seance, point: dict, lignes: list[dict], cle: Callable[[dict], str], apport) -> None:
    """Round after round, from the number of votes: who voted for whom is not known, and the pairing made here is not kept."""
    votants = [m for m in s.membres if m in s.presents or m in s.pouvoirs]
    if len({cle(y) for y in lignes}) != len(lignes):
        raise Irregularite(f"« {point['objet']} » : une seule ligne par candidature")
    for n, tour in enumerate(TOURS, 1):
        voix = {cle(y): _entier(y[tour]) for y in lignes if y.get(tour)}
        if not voix:
            if n == 1:
                raise Irregularite(f"« {point['objet']} » : indiquez les voix du premier tour")
            break
        if sum(voix.values()) > len(votants):
            raise Irregularite(f"« {point['objet']} », tour {n} : plus de voix que de votants, qui sont {len(votants)}")
        suffrages = [k for k, m in voix.items() for _ in range(m)]
        s.voter(point["code"], dict(zip(votants, suffrages + [None] * (len(votants) - len(suffrages)), strict=True)), tour=n, apport=apport)  # fmt: skip


def _premier(x: Guichet, s: Seance, choix: list[str]) -> str:
    if (k := next((k for k in choix if k in s.presents), None)) is None:
        raise Irregularite("Personne ne peut présider parmi les présents")
    return k


def _enregistrer(x: Guichet, v: dict, par: str) -> str:
    c, r = x.c, x.reunion
    rangs, presences = _rang(x), _presences(x)
    presents = [k for champ, k in rangs.items() if v[champ] == PRESENT]
    if not presents:
        raise Irregularite("Sans personne, il n'y a pas de séance")
    maire, membres = c.maire(r.seance), c.conseil(r.seance)
    sans_maire = maire not in membres or any(p["genre"] == ELECTION_MAIRE for p in r.points)
    ordre = c.par_age(membres) if sans_maire else [maire, *c.en_place(c.regles.adjoint, r.seance), *c.par_age(membres)]
    s = c.ouvrir_seance(r.code, next(k for k in ordre if k in presents), par)
    s.arriver(*presents)
    for champ, k in rangs.items():
        if porteur := presences[k][v[champ]]:
            s.donner_pouvoir(k, porteur)
    listes: dict[str, dict] = {}
    comptes, requis = s.quorum()
    if comptes >= requis:
        _voter_tout(x, s, v, listes, maire)
    numeros = c.conclure(x.jour, r.code, s.lever(), par, listes)
    if comptes < requis:
        for p in r.points:
            x.carnet.ajouter_point(x.jour, {k: y for k, y in p.items() if k != "code"}, par)
        return "Le quorum n'est pas atteint. Les points sont remis à l'ordre du jour, convoquez une nouvelle séance"
    return f"La séance est enregistrée. Actes à publier et à transmettre : {', '.join(numeros.values())}" if numeros else "La séance est enregistrée"  # fmt: skip


def _voter_tout(x: Guichet, s: Seance, v: dict, listes: dict[str, dict], maire: str | None) -> None:
    c, r = x.c, x.reunion
    if r.urgence:
        bulletins, deports = _bulletins(x, s, v.get("urgence"))
        if deports:
            raise Irregularite("Personne ne se retire du vote sur l'urgence")
        if not s.ratifier_urgence(c.regles.regles_votes["ordinaire"], bulletins).adopte:
            return
    for n, p in enumerate(r.points, 1):
        lignes = v.get(f"vote_{n}")
        if p["genre"] in ELECTIONS and not lignes:
            raise Irregularite(f"« {p['objet']} » : indiquez les candidatures et leurs voix")
        if p["genre"] == ELECTION_MAIRE:
            noms = x.nommes(c.conseil(r.seance))
            _elire(x, s, p, lignes, lambda y, noms=noms: noms[y["elu"]], c.departage(jour=r.seance))
            if (elu := s.issues[p["code"]].resultat.issue) in s.presents:
                s.presider(elu)
        elif p["genre"] == ELECTION_ADJOINTS:
            noms = x.nommes(c.conseil(r.seance))
            listes[p["code"]] = {y["liste"]: [noms[y[f"adjoint_{i}"]] for i in range(1, p["nombre"] + 1)] for y in lignes}
            _elire(x, s, p, lignes, lambda y: y["liste"], c.departage(listes[p["code"]]))
        elif p["genre"] not in SANS_VOTE:
            retraits = (maire,) if p["genre"] == COMPTES and c.regles.retrait_comptes and maire else ()
            bulletins, deports = _bulletins(x, s, lignes, retraits)
            if (avant := s.president) in deports:
                s.presider(_premier(x, s, [m for m in (*c.en_place(c.regles.adjoint, r.seance), *s.membres) if m not in deports]))
            s.voter(p["code"], bulletins, deports)
            if s.president != avant:
                s.presider(avant)


# --- Acts


def _acte(x: Guichet) -> dict | None:
    return x.c.actes.actes().get(x.objet)


def _vivant(x: Guichet) -> bool:
    return _acte(x) is not None and x.objet not in x.c.actes._annulations()


def _restent(x: Guichet) -> tuple[str, ...]:
    return tuple(f for f in x.c.regles.regles_actes.formalites if f not in x.c.actes.formalites(x.objet)) if _vivant(x) else ()


def _accomplir(x: Guichet, v: dict, par: str) -> str:
    executoire = x.c.accomplir(x.jour, x.objet, v["formalite"], par)
    if v["formalite"] == "publication":
        x.noter.append(("commune.publiee", {"numero": x.objet}))
    return "L'acte est exécutoire" if executoire else "C'est noté. Il manque encore une formalité"


def _executable(x: Guichet) -> bool:
    effet, depuis = x.c.etat.effets.get(x.objet), x.c.actes.en_vigueur_le(x.objet) if _acte(x) else None
    return effet is not None and effet.fait is None and depuis is not None and depuis <= x.jour


def _executer(x: Guichet, v: dict, par: str) -> str:
    _exiger_oui(v)
    return x.c.executer(x.jour, x.objet, par)


PROPRE = "Son propre pouvoir, comme la police municipale"


def _decision(x: Guichet) -> tuple[Champ, ...]:
    pouvoirs = tuple(x.c.regles.delegation(k).nom for k in x.c.etat.delegations)
    return (
        Champ("pouvoir", "En vertu de", CHOIX, choix=(PROPRE, *pouvoirs)), Champ("objet", "Objet"),
        Champ("texte", "Texte", raison="Séparez les articles par une ligne vide"),
        Champ("montant", "Montant, si ce pouvoir a un plafond", NOMBRE, minimum=0, obligatoire=False),
    )  # fmt: skip


def _decider(x: Guichet, v: dict, par: str) -> str:
    codes = {d.nom: k for k, d in x.c.regles.delegations.items()}
    montant = _exact(x, v["montant"]) if "montant" in v else None
    numero = x.c.decider(x.jour, v["objet"], _paragraphes(v["texte"]), par, codes.get(v["pouvoir"]), montant)
    return f"{numero} est signé. Il reste à le publier et à le transmettre"


# --- Staff


def _reglage(x: Guichet) -> dict[str, Champ]:
    lues = {k: ch for r in x.c.personnel.regles.values() for k, ch in donnees_de(r).items()}
    return {k: ch for k, ch in lues.items() if k in DE_L_EMPLOYEUR}


def _regler(x: Guichet, v: dict, par: str) -> None:
    x.noter.append(("commune.reglee", {"identite": v.pop("identite"), "donnees": v}))


def _payer(x: Guichet, v: dict, par: str) -> str:
    factures = x.c.payer_agents(x.jour, *_ordre_de_paie(x, v, par))
    return f"La paie est établie. {len(factures)} sommes attendent d'être payées, dans les comptes de la commune"


def _ordre_de_paie(x: Guichet, v: dict, par: str) -> tuple:
    mois, variables, taux = du_mois(x.bureau, v, par)
    return mois, par, variables, taux


def essayer(x: Guichet, v: dict):
    return essayer_paie(x.bureau, v, x.qui)


def _du_personnel(g: Geste, droit: str | None = None, faire: Callable | None = None) -> Geste:
    return replace(
        g, droit=droit or {RECRUTER: "effectifs"}.get(g.droit, g.droit), champs=lambda x: g.champs(x.bureau),
        faire=faire or (lambda x, v, par: g.faire(x.bureau, v, par)), depart=lambda x: g.depart(x.bureau),
    )  # fmt: skip


def gestes_personnel(objet: str) -> dict[str, Geste]:
    if not objet:
        aide = "Un bulletin établi ne change plus : une erreur se corrige sur le suivant. Les comptes ne reçoivent que des totaux, jamais un nom."
        paie = replace(gestes_de("")["paie"], aide=aide)
        regler = Geste("Dire qui emploie", "effectifs", lambda x: (Champ("identite", "Nom, adresse et numéro officiel, comme sur un bulletin"), *_reglage(x).values()), _regler, depart=lambda x: x.c.personnel.employeur | {"identite": x.identite})  # fmt: skip
        return {"paie": _du_personnel(paie, PAIE, _payer), "employeur": regler}
    if (table := gestes_de(objet)) is GESTES_REGLES:
        return {k: _du_personnel(g) for k, g in table.items()}
    if objet.startswith("emploi-"):  # the council creates posts, and it alone could end one
        return {}
    return {k: _du_personnel(g, "conges" if k == "reponse" else None) for k, g in table.items()}


# --- Books and goods

DU_CONSEIL = {"budget", "modification", "cloture", "affectation"}  # done by carrying out what the council voted


def _des_comptes() -> dict[str, Geste]:
    return {
        k: Geste(f.titre, f.geste, lambda x, f=f: f.champs(x.c.comptes), lambda x, v, par, f=f: f.faire(x.c.comptes, v, x.jour, par) and None, f.aide, f.courante, lambda x, f=f: dict.fromkeys(f.dates, x.jour))
        for k, f in FORMES.items() if k not in DU_CONSEIL
    }  # fmt: skip


def _des_biens(gestes: dict[str, Geste]) -> dict[str, Geste]:
    return {
        k: replace(g, droit={INVENTORIER: "inventorier"}.get(g.droit, g.droit), champs=lambda x, g=g: g.champs(x.reserve), faire=lambda x, v, par, g=g: g.faire(x.reserve, v, par), depart=lambda x, g=g: g.depart(x.reserve))
        for k, g in gestes.items()
    }  # fmt: skip


# --- Civil registers


def _dresser(registre: str) -> Callable:
    def faire(x: Guichet, v: dict, par: str) -> str:
        jugement = v.pop("jugement", None)
        return f"L'acte {x.c.etat_civil.dresser(x.jour, registre, v, par, jugement)} est dressé"

    return faire


JUGEMENT = Champ("jugement", "Jugement", obligatoire=False, raison="Sa référence, quand la déclaration arrive trop tard")


def gestes_etat_civil(x: Guichet) -> dict[str, Geste]:
    e = x.c.etat_civil
    if x.objet:
        qualites = tuple(e.regles.proches.values())
        return {
            "copie": Geste("Délivrer une copie ou un extrait", "delivrer", lambda x: (Champ("forme", "Quoi", CHOIX, choix=("Extrait, sans les parents", "Copie intégrale")), Champ("qualite", "Qui la demande", CHOIX, choix=qualites, obligatoire=False, raison="Vérifiez-le sur une pièce. Laissez vide pour toute autre personne")) if x.objet in e.actes else (), delivrer, "Le registre retient qu'une copie est partie, pas à qui.", True),
            "mention": Geste("Écrire une mention en marge", "etat_civil", lambda x: (Champ("texte", "Mention"), Champ("reference", "Pièce sur laquelle elle repose")) if x.objet in e.actes else (), lambda x, v, par: x.c.etat_civil.mentionner(x.jour, x.objet, v["texte"], v["reference"], par), "L'acte lui-même reste comme il a été dressé."),
        }  # fmt: skip
    gestes = {
        k: Geste(f"Dresser un acte : {r.nom.lower()}", "etat_civil", lambda x, r=r: (*r.champs, *((JUGEMENT,) if r.delai else ())), _dresser(k), courante=True)
        for k, r in e.regles.registres.items()
    }  # fmt: skip
    finies = tuple(str(a) for a in sorted({y.dresse_le.year for y in e.actes.values()} - e.clos) if x.jour > date(a, 12, 30))
    return gestes | {"cloture": Geste("Clore les registres d'une année", "etat_civil", lambda x: un_choix("annee", "Année", finies), lambda x, v, par: x.c.etat_civil.clore(x.jour, int(v["annee"]), par) and None, "Aucun acte ne pourra plus s'y glisser.")}  # fmt: skip


def delivrer(x: Guichet, v: dict, par: str) -> str:
    qualite = next((k for k, y in x.c.etat_civil.regles.proches.items() if y == v.get("qualite")), None)
    return x.c.etat_civil.delivrer(x.jour, x.objet, qualite, par, extrait=v["forme"].startswith("Extrait"))


# --- Services


def _inscrits(x: Guichet, service: str) -> list[str]:
    return sorted(p for f in x.c.services.familles.values() for p in f.inscrits.get(service, ()))


def _ouvrir_famille(x: Guichet, v: dict, par: str) -> str:
    numero = x.carnet.ouvrir_famille(x.jour, v["nom"].strip(), x.compte(v.get("compte")), par)
    if "quotient" in v:
        x.c.services.declarer_quotient(x.jour, numero, _entier(v["quotient"]), par)
    return f"{v['nom']} est inscrite. Dans les comptes, elle s'appelle {numero}"


QUOTIENT = Champ("quotient", "Quotient familial", NOMBRE, minimum=0, obligatoire=False, raison="Sans lui, la famille paie le prix le plus haut")  # fmt: skip


def _pointer(x: Guichet, v: dict, par: str) -> str:
    n = x.c.services.pointer(x.jour, x.objet, [p for i, p in enumerate(_inscrits(x, x.objet), 1) if v[f"present_{i}"]], par)
    return f"{n} présents aujourd'hui"


def _pointage(x: Guichet) -> tuple[Champ, ...]:
    s = x.c.regles.regles_services.services.get(x.objet)
    if s is None or s.reservable or x.jour.weekday() not in s.jours or (x.objet, x.jour) in x.c.services.presences:
        return ()
    return tuple(Champ(f"present_{i}", p, OUI_NON) for i, p in enumerate(_inscrits(x, x.objet), 1))


def _reservations(x: Guichet) -> dict[str, tuple[str, date]]:
    a_venir = ((s, j, f) for (s, j), f in x.c.services.reservations.items() if j > x.jour)
    return {f"{x.c.regles.regles_services.services[s].nom}, {j:%d/%m/%Y}, {f}": (s, j) for s, j, f in a_venir}


def _inscription(x: Guichet) -> tuple[Champ, ...]:
    if not x.familles:
        return ()
    return *un_choix("service", "Service", tuple(_services(x, False))), *un_choix("famille", "Famille", x.familles), Champ("personne", "Qui viendra", raison="Nom et prénom")  # fmt: skip


def _tous_inscrits(x: Guichet) -> dict[str, tuple[str, str]]:
    noms = {k: nom for nom, k in _services(x, False).items()}
    return {f"{p}, {noms[s]}": (s, p) for s in noms for p in _inscrits(x, s)}


def _facturer(x: Guichet, v: dict, par: str) -> str:
    n = len(x.c.facturer(x.jour, v["jusqu_au"], par))
    if not n:
        raise Irregularite("Rien à facturer : les petites sommes attendent la facture suivante")
    return f"{n} familles ont leur facture dans les comptes" if n > 1 else "Une famille a sa facture dans les comptes"


def _effacer_famille(x: Guichet, v: dict, par: str) -> None:
    _exiger_oui(v)
    if x.objet in x.c.services.familles:
        x.c.services.effacer(x.jour, x.objet, par)
    x.carnet.oublier(x.jour, x.objet, par)


GESTES_SERVICES = {
    "famille": Geste("Inscrire une famille", "services", lambda x: (Champ("nom", "Nom de la famille"), *un_choix("compte", "Son compte dans le groupe", tuple(x.noms.values()), obligatoire=False), QUOTIENT), _ouvrir_famille, courante=True),
    "inscription": Geste("Inscrire quelqu'un à un service", "services", _inscription, lambda x, v, par: x.c.services.inscrire(x.jour, _services(x)[v["service"]], v["personne"].strip(), x.famille(v["famille"]), par), courante=True),
    "facturation": Geste("Facturer les familles", "facturer", lambda x: (Champ("jusqu_au", "Jusqu'au", DATE),) if any(f.lignes for f in x.c.services.familles.values()) else (), _facturer, courante=True, depart=lambda x: {"jusqu_au": x.jour}),
    "quotient": Geste("Noter un quotient familial", "services", lambda x: (*un_choix("famille", "Famille", x.familles), replace(QUOTIENT, obligatoire=True, raison="")) if x.familles else (), lambda x, v, par: x.c.services.declarer_quotient(x.jour, x.famille(v["famille"]), _entier(v["quotient"]), par)),
    "depart": Geste("Désinscrire quelqu'un", "services", lambda x: un_choix("inscrit", "Qui", tuple(_tous_inscrits(x))), lambda x, v, par: x.c.services.desinscrire(x.jour, *_tous_inscrits(x)[v["inscrit"]], par)),
    "reservation": Geste("Réserver une salle", "services", lambda x: (*un_choix("service", "Lieu", tuple(_services(x, True))), Champ("le", "Jour", DATE), *un_choix("famille", "Pour", x.familles)) if x.familles and _services(x, True) else (), lambda x, v, par: x.c.services.reserver(x.jour, _services(x)[v["service"]], v["le"], x.famille(v["famille"]), par) and None),
    "liberation": Geste("Annuler une réservation", "services", lambda x: un_choix("reservation", "Réservation", tuple(_reservations(x))), lambda x, v, par: x.c.services.liberer(x.jour, *_reservations(x)[v["reservation"]], par)),
    "correction": Geste("Corriger la prochaine facture", "facturer", lambda x: (*un_choix("famille", "Famille", x.familles), *un_choix("service", "Service", tuple(_services(x))), Champ("montant", "Montant", NOMBRE, raison="Avec un signe moins pour retirer"), MOTIF) if x.familles else (), lambda x, v, par: x.c.services.corriger(x.jour, x.famille(v["famille"]), _services(x)[v["service"]], _exact(x, v["montant"]), v["motif"], par)),
}  # fmt: skip


def _effacable(x: Guichet) -> bool:
    return x.objet in x.carnet.familles and (x.objet not in x.c.services.familles or x.objet in x.c.services.a_effacer(x.jour))


GESTES_FAMILLE = {"effacement": Geste("Effacer cette famille", "services", lambda x: _certain("Effacer ce dossier pour toujours") if _effacable(x) else (), _effacer_famille)}  # fmt: skip
GESTES_SERVICE = {"presences": Geste("Faire la liste du jour", "services", _pointage, _pointer, "Répondez oui pour chaque personne venue aujourd'hui. La liste se fait une seule fois.", True)}  # fmt: skip


# --- Letters


def _ouverte(x: Guichet) -> bool:
    return x.objet in x.c.courrier.lettres and x.c.courrier.lettres[x.objet].reponse is None


def _efface_lettre(x: Guichet, v: dict, par: str) -> None:
    _exiger_oui(v)
    x.c.courrier.effacer(x.jour, x.objet, par)


GESTES_COURRIER = {"arrivee": Geste("Enregistrer un courrier reçu aujourd'hui", "courrier", lambda x: (Champ("correspondant", "De qui"), Champ("objet", "Objet"), Champ("service", "Qui doit y répondre"), Champ("reponse", "Il attend une réponse", OUI_NON)), lambda x, v, par: f"C'est le courrier {x.c.courrier.recevoir(x.jour, v['correspondant'], v['objet'], v['service'], par, sans_reponse=not v['reponse'])}", courante=True, depart=lambda x: {"reponse": True})}  # fmt: skip
GESTES_LETTRE = {
    "reponse": Geste("Noter la réponse", "courrier", lambda x: (Champ("reference", "Réponse envoyée, ou pourquoi il n'y en a pas"),) if _ouverte(x) else (), lambda x, v, par: x.c.courrier.repondre(x.jour, x.objet, v["reference"], par), courante=True),
    "transfert": Geste("Confier à un autre service", "courrier", lambda x: (Champ("service", "Service"),) if _ouverte(x) else (), lambda x, v, par: x.c.courrier.confier(x.jour, x.objet, v["service"], par)),
    "effacement": Geste("Effacer ce courrier", "courrier", lambda x: _certain("Effacer ce courrier pour toujours") if x.objet in x.c.courrier.a_effacer(x.jour) else (), _efface_lettre),
}  # fmt: skip


# --- Desks that a town hall opens when it needs them


def _lieux(x: Guichet) -> tuple[str, ...]:
    return () if "urbanisme" in x.carnet.plus or not x.c.etat.installe_le else tuple(LIEUX)


def _a_proposer(x: Guichet) -> dict[str, str]:
    if not x.c.etat.installe_le:
        return {}
    tenus = x.abonnes.services if "abonnements" in x.carnet.plus else {}
    return {nom: k for k, nom in services_proposes().items() if k not in tenus}


def _etendre(x: Guichet, ou: str, code: str, textes: dict[str, str]) -> str:
    x.noter.append(("commune.etendue", {"ou": ou, "code": code, "textes": textes}))
    return "C'est ouvert"


GESTES_OUVERTURE = {
    "ouvrir-urbanisme": Geste("Ouvrir l'urbanisme", "conseil", lambda x: un_choix("lieu", "Plan, cadastre et règles", _lieux(x)), lambda x, v, par: _etendre(x, "urbanisme", "", copier_lieu(v["lieu"])), "Une carte des parcelles, le plan, les demandes de permis et la taxe."),
    "ouvrir-abonnement": Geste("Ouvrir un service à abonnés", "conseil", lambda x: un_choix("service", "Service", tuple(_a_proposer(x))), lambda x, v, par: _etendre(x, "abonnements", _a_proposer(x)[v["service"]], copier_service(_a_proposer(x)[v["service"]])), "L'eau ou les déchets : abonnements, relevés, factures et paiements."),
}  # fmt: skip
GESTES_CONSEIL = {
    "convocation": Geste("Convoquer le conseil", "conseil", _convocation, _convoquer, "L'ordre du jour préparé part avec la convocation. Chaque décision est d'abord essayée, pour ne rien voter en vain.", True),
    **_gestes_points(),
    "installation": Geste("Installer un conseil", "conseil", _installation, _installer, "Le conseil élu, dans l'ordre du tableau. Un nouveau conseil remplace le précédent."),
    "cessation": Geste("Noter un départ du conseil", "conseil", _cessation, _cesser),
    **GESTES_OUVERTURE,
    "fonction": Geste("Confier ou retirer une fonction", "habiliter", _habilitation, _habiliter, "Aux agents de la mairie. Les élus tiennent la leur du conseil."),
}  # fmt: skip
GESTES_POINT = {"retrait": Geste("Retirer ce point", "conseil", lambda x: _certain("Le retirer de l'ordre du jour en préparation") if x.objet in x.carnet.points else (), lambda x, v, par: _exiger_oui(v) or x.carnet.oublier(x.jour, x.objet, par))}  # fmt: skip
GESTES_SEANCE = {"tenue": Geste("Enregistrer la séance", "conseil", _tenue, _enregistrer, "Une fois la séance finie : qui était là, et ce que chaque vote a donné.", True, _depart_tenue)}  # fmt: skip
GESTES_ACTES = {"decision": Geste("Prendre un arrêté ou une décision", "decider", _decision, _decider, "Le maire signe seul, par son propre pouvoir ou parce que le conseil le lui a confié.", True)}  # fmt: skip
GESTES_ACTE = {
    "formalite": Geste("Noter une formalité faite", "publier", lambda x: un_choix("formalite", "Formalité", _restent(x)), _accomplir, "L'app ne publie ni ne transmet rien elle-même : notez ici ce qui a été fait.", True),
    "execution": Geste("Exécuter ce que le conseil a voté", "conseil", lambda x: _certain("L'inscrire dans les comptes, les emplois ou les tarifs") if _executable(x) else (), _executer, courante=True),
    "annulation": Geste("Noter une annulation", "publier", lambda x: (Champ("motif", "Pourquoi, et par qui"),) if _vivant(x) else (), lambda x, v, par: x.c.annuler(x.jour, x.objet, v["motif"], par), "Par un juge, par exemple. Ce qui a déjà été exécuté est à défaire à la main."),
}  # fmt: skip
COMPTES_DE_LA_COMMUNE = _des_comptes()
BIENS, BIEN = _des_biens(GESTES_BIENS), _des_biens(GESTES_BIEN)


def gestes_du_guichet(ou: str, x: Guichet) -> dict[str, Geste]:
    """Every form of a desk, whoever asks."""
    o = x.objet
    if ou == "conseil":
        return GESTES_CONSEIL if not o else GESTES_POINT if o.startswith("point-") else GESTES_SEANCE
    if ou == "services":
        return GESTES_SERVICES if not o else GESTES_FAMILLE if o.startswith("famille-") else GESTES_SERVICE
    if ou == "personnel":
        return gestes_personnel(o)
    if ou == "etat-civil":
        return gestes_etat_civil(x)
    if ou == "urbanisme":
        return gestes_urbanisme(o)
    if ou == "abonnements":
        return GESTES_ABONNE if o else gestes_abonnements(x.abonnes.services)
    simples = {"actes": (GESTES_ACTES, GESTES_ACTE), "comptes": (COMPTES_DE_LA_COMMUNE, {}), "biens": (BIENS, BIEN), "courrier": (GESTES_COURRIER, GESTES_LETTRE)}  # fmt: skip
    return simples[ou][bool(o)]
