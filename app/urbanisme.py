"""Land and building in the town hall: plots through time, projects held against the plan, permissions and the tax that follows.

The rules are in `modules/urbanisme`. The plan, the plots of the first day and the country's rules are copied when the desk opens;
everything after that is a journal, whose contents about a person can be erased.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, fields, replace
from datetime import date

from app.chiffrage import Fiche
from app.comptes import un_choix
from app.gestes import Geste
from modules.agents.journal import Journal
from modules.demarches.dossier import ACCORD, ACCORDE, REFUS, REFUSE, RETIRE, Demarche, lire_demarche
from modules.dette_publique.scenarios import RACINE
from modules.registres.champs import CHOIX, LISTE, NOMBRE, OUI_NON, Champ
from modules.reglement import Irregularite
from modules.regles.legislation import Legislation, lire_legislation
from modules.urbanisme.autorisation import Droit, Formalite, Instruction, Taxe, formalite, lire_droit, ouvrir, taxe
from modules.urbanisme.cadastre import Cadastre, lire_cadastre
from modules.urbanisme.geometrie import Forme, lire_forme
from modules.urbanisme.plan import Avis, Plan, Projet, examiner, lire_plan, lire_projet

MEMBRE, SIEN = "membre", "sien"  # what any member may do, and what only the person concerned may
DOSSIER = "regles/urbanisme"
LIEUX = {"Un village inventé, avec les règles de la France": ("exemple-plan", "exemple-cadastre", "fr")}
SUR_PLAN = {"emprise", "recul_limites", "recul_voie"}  # measured on the drawings
LUES = {"emprise_creee", "zone_urbaine", "protege", "hauteur"}  # known from the plan, so not asked
FINIS = {ACCORDE, REFUSE, RETIRE}


@dataclass(frozen=True)
class Lieu:
    """What was copied: the plan, the plots as they were, and the law."""

    plan: Plan
    cadastre: str
    droit: Droit

    def __deepcopy__(self, _) -> "Lieu":
        return self


def copier_lieu(nom: str) -> dict[str, str]:
    plan, cadastre, droit = LIEUX[nom]
    d = lire_droit(RACINE / DOSSIER / f"{droit}.toml")
    fichiers = {
        "plan": f"{DOSSIER}/{plan}.toml",
        "cadastre": f"{DOSSIER}/{cadastre}.toml",
        "droit": f"{DOSSIER}/{droit}.toml",
        **{f"regles.{i}": r for i, r in enumerate(d.regles)},
        **{f"demarche.{i}": f"regles/demarches/{x}.toml" for i, x in enumerate(d.demarches)},
    }
    return {k: (RACINE / f).read_text(encoding="utf-8") for k, f in fichiers.items()}


def _nommes(textes: dict[str, str], prefixe: str) -> list[Fiche]:
    return [Fiche(f"{k}.toml", x) for k, x in sorted(textes.items()) if k.startswith(prefixe)]


def lire_lieu(textes: dict[str, str]) -> Lieu:
    """A file changed since the copy changes nothing."""
    loi = lire_legislation(*_nommes(textes, "regles."))
    demarches = [lire_demarche(f) for f in _nommes(textes, "demarche.")]

    def demarche(self, niveau: int) -> Demarche:
        return demarches[niveau - 1]

    lu = lire_droit(Fiche("droit.toml", textes["droit"]))
    droit = type("DroitCopie", (Droit,), {"loi": loi, "demarche": demarche})(**{f.name: getattr(lu, f.name) for f in fields(lu)})
    return Lieu(lire_plan(Fiche("plan.toml", textes["plan"])), textes["cadastre"], droit)


@dataclass
class Demande:
    """A project handed in: what the plan said of it that day, and the request that follows."""

    qui: str
    projet: Projet
    avis: Avis
    formalite: Formalite
    instruction: Instruction
    terrain: dict[str, Forme]  # its plots, as they were that day
    taxe: Taxe | None = None

    @property
    def dossier(self):
        return self.instruction.dossier

    def statut(self, jour: date) -> str:
        if self.dossier.etat(jour).statut not in FINIS and self.instruction.abandonne(jour):
            return "abandonné"
        return self.dossier.issue(jour)

    def finie(self, jour: date) -> bool:
        return self.statut(jour) in {*FINIS, "abandonné"}


class Terrains(Journal):
    GESTES = {"terrain": "tenir le cadastre et les autorisations"}  # noqa: RUF012

    def __init__(self, lieu: Lieu):
        super().__init__()
        self.lieu = lieu
        self.cadastre: Cadastre = lire_cadastre(Fiche("cadastre.toml", lieu.cadastre))
        self.demandes: dict[str, Demande] = {}

    def ecrire_fait(self, genre: str, code: str, jour: date, par: str, **contenu) -> None:
        self._noter("terrain", genre, code, jour, par, **contenu)

    def titulaire(self, code: str) -> str | None:
        """Whose request it is. None for a plot."""
        return self.demandes[code].qui if code in self.demandes else None

    # --- Plots

    def _a_vente(self, code: str, c: dict, jour: date) -> None:
        self.cadastre.muter(jour, code, c["parts"], c["acte"])

    def _a_division(self, code: str, c: dict, jour: date) -> None:
        filles = {k: lire_forme([coins], k) for k, coins in c["filles"].items()}
        self.cadastre.diviser(jour, code, filles, c["acte"])

    def _a_reunion(self, code: str, c: dict, jour: date) -> None:
        self.cadastre.reunir(jour, c["parcelles"], code, c["acte"])

    # --- Projects

    def etudier(self, fiche: dict, jour: date) -> tuple[Projet, Avis, Formalite]:
        projet = lire_projet(fiche, "projet")
        avis = examiner(self.lieu.plan, self.cadastre, projet, jour)
        return projet, avis, formalite(self.lieu.droit, projet, avis)

    def deposer(self, jour: date, qui: str, fiche: dict, par: str) -> str:
        code = f"projet-{1 + sum(e['genre'] == 'projet' for e in self.journal)}"
        self.ecrire_fait("projet", code, jour, par, qui=qui, projet=fiche)
        return code

    def _a_projet(self, code: str, c: dict, jour: date) -> None:
        projet, avis, f = self.etudier(c["projet"], jour)
        i = ouvrir(self.lieu.droit, f, "commune", c["qui"], jour)
        i.dossier.deposer(jour, {})
        terrain = {p: self.cadastre.lire(p).contour for p in projet.parcelles}
        self.demandes[code] = Demande(c["qui"], projet, avis, f, i, terrain)

    def _a_pieces(self, code: str, c: dict, jour: date) -> None:
        self.demandes[code].dossier.fournir(jour, *c["pieces"])

    def _a_reclamation(self, code: str, c: dict, jour: date) -> None:
        self.demandes[code].instruction.reclamer(jour, *c["pieces"])

    def _a_etape(self, code: str, c: dict, jour: date) -> None:
        self.demandes[code].dossier.franchir(jour, c["etape"], c["avis"])

    def _a_decision(self, code: str, c: dict, jour: date) -> None:
        self.demandes[code].dossier.decider(jour, c["sens"], c["motif"], c["signe"])

    def _a_retrait(self, code: str, c: dict, jour: date) -> None:
        self.demandes[code].dossier.retirer(jour)

    def _a_recours(self, code: str, c: dict, jour: date) -> None:
        self.demandes[code].dossier.former_recours(jour, c["recours"], c["motif"])

    def _a_reponse(self, code: str, c: dict, jour: date) -> None:
        self.demandes[code].dossier.repondre_recours(jour, c["recours"], c["succes"], c["motif"])

    def _a_taxe(self, code: str, c: dict, jour: date) -> None:
        d = self.demandes[code]
        d.taxe = taxe(self.lieu.droit, c["donnees"], d.dossier.etat(jour).depuis)

    def oublier(self, jour: date, code: str, par: str) -> None:
        self._oublier("terrain", code, jour, par)

    def _a_effacement(self, code: str, c: dict, jour: date) -> None:
        self.demandes.pop(code, None)


# --- What a project is asked. It comes from the plan and from the law: another country asks other things.


def _donnees(loi: Legislation, *but: str) -> list[str]:
    """The data that some rules read, directly or not."""
    vues, suite = set(), list(but)
    while suite:
        if (nom := suite.pop()) in vues:
            continue
        vues.add(nom)
        if nom in loi.regles:
            suite += [x for v in loi.regles[nom].versions for x in re.findall(r"[a-z_]\w*", v.contenu.texte)]
    return [x for x in loi.donnees if x in vues]


def champs_de_donnees(loi: Legislation, codes: list[str]) -> tuple[Champ, ...]:
    """A rate is asked in %, as people say it."""
    champs = []
    for k in codes:
        d, taux = loi.donnees[k], k.startswith("taux_")
        genre = OUI_NON if isinstance(d.defaut, bool) else NOMBRE
        minimum = None if genre == OUI_NON else 0
        champs.append(Champ(k, d.nom + (", en %" if taux else ""), genre, d.defaut is None, minimum=minimum))
    return tuple(champs)


def lire_donnees(codes: list[str], v: dict) -> dict[str, float]:
    return {k: v[k] / 100 if k.startswith("taux_") else v[k] for k in codes if k in v}


def travaux(droit: Droit) -> list[str]:
    return [k for k in _donnees(droit.loi, "formalite", "delai_instruction", "architecte") if k not in LUES]


def donnees_taxe(droit: Droit) -> list[str]:
    return _donnees(droit.loi, *droit.beneficiaires)


def _mesures(plan: Plan) -> tuple[Champ, ...]:
    """What the plan limits and no drawing shows. The project may leave it out: the rule is then one to check."""
    lues: dict[str, Champ] = {}
    for s in (*plan.zones, *plan.servitudes):
        for r in s.regles:
            if r.mesure not in SUR_PLAN:
                unite = f", en {r.unite}" if r.unite else ""
                lues.setdefault(r.mesure, Champ(f"m_{r.mesure}", r.nom + unite, NOMBRE, False, minimum=0))
            if r.par:
                lues.setdefault(r.par, Champ(f"m_{r.par}", f"Nombre de {r.par}", NOMBRE, False, minimum=0))
    return tuple(lues.values())


def noms_des_mesures(plan: Plan) -> dict[str, str]:
    return {c.code[2:]: c.nom.lower() for c in _mesures(plan)}


def _en_parts(plan: Plan) -> set[str]:
    return {r.mesure for s in (*plan.zones, *plan.servitudes) for r in s.regles if r.unite == "%"}


BATIMENT = (
    Champ("x", "Vers l'est, en m", NOMBRE),
    Champ("y", "Vers le nord, en m", NOMBRE),
    Champ("largeur", "Largeur d'ouest en est, en m", NOMBRE, minimum=0.1),
    Champ("profondeur", "Profondeur du sud au nord, en m", NOMBRE, minimum=0.1),
)


def champs_projet(x) -> tuple[Champ, ...]:
    t = x.terrains
    parcelle = un_choix("parcelle", "Parcelle", tuple(sorted(t.cadastre.au(x.jour))))
    loi = t.lieu.droit.loi
    return (
        Champ("nom", "Nom du projet", raison="Quelques mots, comme « garage » ou « maison ». Pas de nom de personne"),
        Champ("parcelles", "Parcelle", LISTE, champs=parcelle),
        Champ("usage", "À quoi servira-t-il", CHOIX, choix=tuple(t.lieu.plan.usages.values())),
        Champ("batiments", "Bâtiment, vu d'en haut", LISTE, champs=BATIMENT, obligatoire=False, raison="Un rectangle : d'abord la place de son coin sud-ouest sur la carte, puis sa taille"),
        Champ("deja_bati", "Surface déjà bâtie et gardée, en m²", NOMBRE, False, minimum=0),
        *_mesures(t.lieu.plan),
        *champs_de_donnees(loi, travaux(t.lieu.droit)),
    )  # fmt: skip


def depart_projet(x) -> dict:
    loi = x.terrains.lieu.droit.loi
    sur = {"parcelles": [{"parcelle": x.objet}]} if x.objet in x.terrains.cadastre.parcelles else {}
    return sur | {k: loi.donnees[k].defaut for k in travaux(x.terrains.lieu.droit) if isinstance(loi.donnees[k].defaut, bool)}


def _rectangle(b: dict) -> list[list[float]]:
    x, y, largeur, profondeur = (b[k] for k in ("x", "y", "largeur", "profondeur"))
    return [[x, y], [x + largeur, y], [x + largeur, y + profondeur], [x, y + profondeur]]


def fiche_projet(x, v: dict) -> dict:
    plan, parts = x.terrains.lieu.plan, _en_parts(x.terrains.lieu.plan)
    mesures = {k[2:]: n / 100 if k[2:] in parts else n for k, n in v.items() if k.startswith("m_")}
    return {
        "nom": " ".join(v["nom"].split()),
        "parcelles": [p["parcelle"] for p in v["parcelles"]],
        "usage": next(k for k, nom in plan.usages.items() if nom == v["usage"]),
        "contours": [[_rectangle(b)] for b in v.get("batiments", ())],
        "deja_bati": v.get("deja_bati", 0),
        "mesures": mesures,
        "travaux": lire_donnees(travaux(x.terrains.lieu.droit), v),
    }


def _deposer(x, v: dict, par: str) -> str:
    code = x.terrains.deposer(x.jour, x.qui_agit, fiche_projet(x, v), par)
    d = x.terrains.demandes[code]
    manque = "Il reste à remettre les pièces" if d.dossier.etat(x.jour).manquantes else "Le dossier est complet"
    return f"{d.formalite.demarche.nom} : la demande est déposée sous le numéro {code}. {manque}"


def essayer_projet(x, v: dict) -> tuple[Projet, Avis, Formalite]:
    return x.terrains.etudier(fiche_projet(x, v), x.jour)


# --- One request


def _demande(x) -> Demande | None:
    return x.terrains.demandes.get(x.objet)


def _en_cours(x) -> bool:
    return (d := _demande(x)) is not None and not d.finie(x.jour)


def _pieces(x, attendues: bool) -> tuple[Champ, ...]:
    """Documents to hand in, or to ask for."""
    if not _en_cours(x):
        return ()
    dossier = _demande(x).dossier
    recues = dossier._recues(x.jour)
    return tuple(
        Champ(f"p_{p.code}", p.nom + ("" if p.obligatoire else ", si le projet le demande"), OUI_NON)
        for p in dossier.demarche.pieces
        if p.code not in recues and (attendues or p.obligatoire)
    )


def _aucune(attendues: bool) -> Callable:
    return lambda x: {c.code: False for c in _pieces(x, attendues)}


def _cochees(v: dict) -> list[str]:
    if not (oui := [k[2:] for k, y in v.items() if k.startswith("p_") and y]):
        raise Irregularite("Répondez oui pour au moins une pièce")
    return oui


def _dire(x, genre: str, par: str, mot: str, prevenir: bool = True, **contenu) -> str:
    x.terrains.ecrire_fait(genre, x.objet, x.jour, par, **contenu)
    if prevenir:
        x.noter.append(("commune.signalee", {"pour": [_demande(x).qui], "lien": f"/commune/urbanisme/{x.objet}"}))
    return mot


def _reclamer(x, v: dict, par: str) -> str:
    mot = _dire(x, "reclamation", par, "", pieces=_cochees(v))
    limite = _demande(x).dossier.evenements[-1]["limite"]
    return mot + f"C'est demandé. La personne a jusqu'au {limite:%d/%m/%Y} pour les remettre"


def _etape(x) -> str | None:
    if not _en_cours(x):
        return None
    dossier = _demande(x).dossier
    faites = [e["etape"] for e in dossier.evenements if e["genre"] == "étape"]
    return next((y for y in dossier.demarche.etapes if y not in faites), None)


SENS = {"Accorder": ACCORD, "Refuser": REFUS}


def _decision(x) -> tuple[Champ, ...]:
    if (d := _demande(x)) is None:
        return ()
    etat = d.dossier.etat(x.jour)  # a refusal by silence can still be turned into an answer
    if not (_en_cours(x) or (etat.implicite and etat.statut == REFUSE)):
        return ()
    raison = "À dire pour un refus, et pour accorder un projet qui enfreint le plan"
    return Champ("sens", "Réponse", CHOIX, choix=tuple(SENS)), Champ("motif", "Pourquoi", obligatoire=False, raison=raison)


def _decider(x, v: dict, par: str) -> str:
    sens, motif = SENS[v["sens"]], v.get("motif", "")
    if sens == ACCORD and _demande(x).avis.conforme is False and not motif:
        raise Irregularite("Ce projet enfreint le plan. Dites pourquoi vous l'accordez")
    return _dire(x, "decision", par, "La réponse est donnée. Le délai de recours court à partir d'aujourd'hui", sens=sens, motif=motif, signe=par)  # fmt: skip


def _recours(x) -> dict[str, str]:
    """The appeals still open to the person today."""
    if (d := _demande(x)) is None or d.dossier.etat(x.jour).statut != REFUSE:
        return {}
    ouverts, formes = {}, {e["code"] for e in d.dossier.evenements if e["genre"] == "recours"}
    for r in d.dossier.demarche.recours:
        try:
            limite = d.dossier.recours_jusquau(r.code, x.jour)
        except Irregularite:
            continue
        if r.code not in formes and (limite is None or x.jour <= limite):
            ouverts[r.nom] = r.code
    return ouverts


def _sans_reponse(x) -> dict[str, str]:
    if (d := _demande(x)) is None:
        return {}
    noms = {r.code: r.nom for r in d.dossier.demarche.recours}
    formes = [e["code"] for e in d.dossier.evenements if e["genre"] == "recours"]
    return {noms[k]: k for k in formes if d.dossier._reponse(k, x.jour) is None}


def _certain(titre: str) -> tuple[Champ, ...]:
    return (Champ("certain", titre, OUI_NON),)


def _si_oui(faire: Callable) -> Callable:
    def suite(x, v: dict, par: str):
        if not v["certain"]:
            raise Irregularite("Rien n'est fait tant que vous répondez non")
        return faire(x, v, par)

    return suite


def champs_taxe(x) -> tuple[Champ, ...]:
    droit = x.terrains.lieu.droit
    return champs_de_donnees(droit.loi, donnees_taxe(droit))


def depart_taxe(x) -> dict:
    droit = x.terrains.lieu.droit
    return {k: d for k in donnees_taxe(droit) if isinstance(d := droit.loi.donnees[k].defaut, bool)}


def essayer_taxe(x, v: dict) -> Taxe:
    droit = x.terrains.lieu.droit
    return taxe(droit, lire_donnees(donnees_taxe(droit), v), x.jour)


def _taxer(x, v: dict, par: str) -> str:
    _dire(x, "taxe", par, "", donnees=lire_donnees(donnees_taxe(x.terrains.lieu.droit), v))
    return "La taxe est calculée. L'app ne l'envoie à personne : l'administration fiscale la demande elle-même"


def _accordee(x) -> bool:
    return (d := _demande(x)) is not None and d.dossier.etat(x.jour).statut == ACCORDE


# --- Plots

CODE = {"format": r"[A-Z][A-Z0-9]{0,7}\d", "attendu": "une ou plusieurs majuscules puis un numéro, comme A6"}
ACTE = Champ("acte", "Acte qui le prouve", raison="Sa référence, sans nom de personne")
PARTS = Champ("parts", "Propriétaire", LISTE, raison="Les parts font un tout", champs=(
    Champ("qui", "Son code", format=r"P-\d{3,}", attendu="P- puis trois chiffres au moins, jamais un nom"),
    Champ("part", "Sa part", format=r"1|\d{1,4}/\d{1,4}", attendu="1, ou une fraction comme 1/2"),
))  # fmt: skip
COINS = r"\s*-?\d+([.,]\d+)?\s+-?\d+([.,]\d+)?\s*"
FILLES = Champ("filles", "Nouvelle parcelle", LISTE, raison="Ensemble, elles couvrent exactement l'ancienne", champs=(
    Champ("code", "Son numéro", **CODE),
    Champ("coins", "Ses coins, dans l'ordre", format=rf"{COINS}(;{COINS}){{2,}}", attendu="est puis nord en mètres, séparés par des points-virgules, comme 20 0 ; 35 0 ; 35 30 ; 20 30"),
))  # fmt: skip


def _vendre(x, v: dict, par: str) -> None:
    if len({p["qui"] for p in v["parts"]}) != len(v["parts"]):
        raise Irregularite("Une seule ligne par propriétaire")
    x.terrains.ecrire_fait("vente", x.objet, x.jour, par, parts={p["qui"]: p["part"] for p in v["parts"]}, acte=v["acte"])


def _diviser(x, v: dict, par: str) -> str:
    filles = {}
    for f in v["filles"]:
        if f["code"] in filles:
            raise Irregularite(f"Deux parcelles portent le numéro {f['code']}")
        filles[f["code"]] = [[float(n.replace(",", ".")) for n in coin.split()] for coin in f["coins"].split(";")]
        try:
            lire_forme([filles[f["code"]]], f["code"])
        except ValueError as e:
            raise Irregularite(f"{f['code']} : ces coins ne dessinent pas une parcelle. Donnez-les dans l'ordre du tour") from e
    x.terrains.ecrire_fait("division", x.objet, x.jour, par, filles=filles, acte=v["acte"])
    return f"{x.objet} est remplacée par {', '.join(filles)}"


def _reunion(x) -> tuple[Champ, ...]:
    actives = tuple(sorted(x.terrains.cadastre.au(x.jour)))
    if len(actives) < 2:
        return ()
    return Champ("parcelles", "Parcelle à réunir", LISTE, champs=un_choix("parcelle", "Parcelle", actives)), Champ("code", "Numéro de la nouvelle", **CODE), ACTE  # fmt: skip


def _reunir(x, v: dict, par: str) -> str:
    x.terrains.ecrire_fait("reunion", v["code"], x.jour, par, parcelles=[p["parcelle"] for p in v["parcelles"]], acte=v["acte"])
    return f"La parcelle {v['code']} est créée"


def _si_active(champs: tuple[Champ, ...]) -> Callable:
    return lambda x: champs if x.objet in x.terrains.cadastre.au(x.jour) else ()


PROJET = Geste("Étudier ou déposer un projet", MEMBRE, champs_projet, _deposer, "L'app compare le projet au plan et dit quelle autorisation demander. Vous pouvez essayer autant de fois que vous voulez avant de déposer.", True, depart_projet)  # fmt: skip
GESTES_URBANISME = {
    "projet": PROJET,
    "estimation": Geste("Estimer la taxe d'aménagement", MEMBRE, champs_taxe, lambda x, v, par: None, "Un calcul, qui ne garde rien. Les taux sont votés par la commune et par le département.", False, depart_taxe),
    "reunion": Geste("Réunir des parcelles", "publier", _reunion, _reunir),
}  # fmt: skip
GESTES_PARCELLE = {
    "projet": replace(PROJET, titre="Étudier un projet ici", champs=lambda x: champs_projet(x) if x.objet in x.terrains.cadastre.au(x.jour) else ()),
    "vente": Geste("Noter un changement de propriétaire", "publier", _si_active((PARTS, ACTE)), _vendre),
    "division": Geste("Diviser cette parcelle", "publier", _si_active((FILLES, ACTE)), _diviser),
}  # fmt: skip
GESTES_DEMANDE = {
    "pieces": Geste("Dire quelles pièces sont remises", SIEN, lambda x: _pieces(x, True), lambda x, v, par: _dire(x, "pieces", par, "C'est noté", False, pieces=_cochees(v)), "L'app garde la liste, pas les plans eux-mêmes : remettez-les à la mairie.", True, _aucune(True)),
    "reclamation": Geste("Réclamer des pièces", "publier", lambda x: _pieces(x, False), _reclamer, "Dans le mois qui suit le dépôt. Le délai de réponse repart quand elles arrivent.", True, _aucune(False)),
    "etape": Geste("Noter un accord ou une étape", "publier", lambda x: (Champ("avis", f"{y}, ce qui a été répondu"),) if (y := _etape(x)) else (), lambda x, v, par: _dire(x, "etape", par, "C'est noté", False, etape=_etape(x), avis=v["avis"]), courante=True),
    "decision": Geste("Répondre à la demande", "decider", _decision, _decider, "L'avis du plan est une aide. C'est vous qui décidez, et votre nom reste au dossier.", True),
    "taxe": Geste("Calculer la taxe", "publier", lambda x: champs_taxe(x) if _accordee(x) else (), _taxer, "Avec les valeurs de l'année où l'autorisation a été donnée.", True, depart_taxe),
    "recours": Geste("Contester le refus", SIEN, lambda x: (*un_choix("recours", "Devant qui", tuple(_recours(x))), Champ("motif", "Pourquoi")) if _recours(x) else (), lambda x, v, par: _dire(x, "recours", par, "Votre recours est noté. L'app ne l'envoie à aucun tribunal", False, recours=_recours(x)[v["recours"]], motif=v["motif"]), courante=True),
    "reponse": Geste("Noter la réponse à un recours", "decider", lambda x: (*un_choix("recours", "Recours", tuple(_sans_reponse(x))), Champ("succes", "Le refus est annulé", OUI_NON), Champ("motif", "Pourquoi")) if _sans_reponse(x) else (), lambda x, v, par: _dire(x, "reponse", par, "C'est noté", recours=_sans_reponse(x)[v["recours"]], succes=v["succes"], motif=v["motif"])),
    "retrait": Geste("Retirer ma demande", SIEN, lambda x: _certain("Retirer cette demande pour de bon") if _en_cours(x) else (), _si_oui(lambda x, v, par: _dire(x, "retrait", par, "La demande est retirée", False))),
    "effacement": Geste("Effacer ce dossier", "publier", lambda x: _certain("Effacer ce dossier pour toujours") if _demande(x) and _demande(x).finie(x.jour) else (), _si_oui(lambda x, v, par: x.terrains.oublier(x.jour, x.objet, par)), "Une autorisation se garde tant qu'elle peut servir ou être contestée. Voyez la durée avec les archives."),
}  # fmt: skip


def gestes_urbanisme(objet: str) -> dict[str, Geste]:
    return GESTES_URBANISME if not objet else GESTES_DEMANDE if objet.startswith("projet-") else GESTES_PARCELLE
