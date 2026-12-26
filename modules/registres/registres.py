"""The registers of an institution: people, organisations, addresses, goods, or whatever its rules declare.

Nothing is overwritten. A change says from which day it is true, and the register remembers the day it learned it, so one can
ask both "where did she live in March?" and "what did we believe in March?". A correction is a change dated from the day the
wrong value started.

Yet a person can be erased. What happened is a chain of events that hold no information, only a sealed fingerprint of it. The
information sits apart: erasing it leaves the chain whole. The seal is salted, or one could find a name by trying them all.

`auteur` is an office or an opaque identifier, never a name: it stays in the chain.
"""

import json
import secrets
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from modules.deliberation.textes import empreinte
from modules.registres.champs import DATE, Champ, erreurs
from modules.registres.regles import ReglesRegistres
from modules.reglement import Irregularite

ORIGINE = "0" * 64
INSCRIPTION, CHANGEMENT, CLOTURE = "inscription", "changement", "clôture"
LIEN, FIN_DE_LIEN, EFFACEMENT = "lien", "fin de lien", "effacement"
A_VENIR, ACTIVE, CLOSE, EFFACEE = "à venir", "active", "close", "effacée"


@dataclass(frozen=True)
class Lien:
    code: str
    type: str
    de: str
    vers: str
    depuis: date
    fin: date | None  # the first day without it
    valeurs: dict


def _aplatir(valeur) -> str:
    """The same name with or without accents, capitals or hyphens."""
    if isinstance(valeur, date):
        return valeur.isoformat()
    sans_accents = unicodedata.normalize("NFKD", str(valeur)).casefold()
    return "".join(c for c in sans_accents if c.isalnum())


def _coder(valeurs: dict) -> dict:
    return {k: v.isoformat() if isinstance(v, date) else v for k, v in valeurs.items()}


def _decoder(champs: tuple[Champ, ...], valeurs: dict) -> dict:
    dates = {c.code for c in champs if c.type == DATE}
    return {k: date.fromisoformat(v) if k in dates and v else v for k, v in valeurs.items()}


@dataclass
class Registres:
    regles: ReglesRegistres
    journal: list[dict] = field(default_factory=list)
    contenus: dict[int, dict] = field(default_factory=dict)  # rank of the event to what it says; missing once erased

    def __post_init__(self):
        self._par_code: dict[str, list[dict]] = {}
        for e in self.journal:
            self._par_code.setdefault(e["code"], []).append(e)

    # --- Writing

    def _noter(self, jour: date, genre: str, code: str, auteur: str, **contenu) -> None:
        if self.journal and jour < date.fromisoformat(self.journal[-1]["jour"]):
            raise Irregularite("Une écriture ne peut pas être datée avant la précédente")
        if not auteur.strip():
            raise Irregularite("Une écriture dit qui l'a faite")
        rang = len(self.journal) + 1
        contenu = json.loads(json.dumps(contenu, ensure_ascii=False, allow_nan=False)) | {"sel": secrets.token_hex(16)}
        corps = {
            "rang": rang,
            "jour": jour.isoformat(),
            "genre": genre,
            "code": code,
            "auteur": auteur,
            "scelle": empreinte(contenu),
            "precedente": self.tete,
        }
        e = corps | {"empreinte": empreinte(corps)}
        self.journal.append(e)
        self.contenus[rang] = contenu
        self._par_code.setdefault(code, []).append(e)

    def inscrire(
        self, jour: date, registre: str, valeurs: dict, auteur: str, depuis: date | None = None, distincte: bool = False
    ) -> str:
        """Open a record and return its code. `distincte` confirms that it is not one of those that look like it."""
        type_ = self._registre(registre)
        if fautes := erreurs(type_.champs, valeurs):
            raise Irregularite(". ".join(fautes))
        self._verifier_uniques(registre, valeurs)
        if not distincte and (proches := self.ressemblantes(registre, valeurs)):
            raise Irregularite(
                f"Peut-être déjà inscrit : {', '.join(proches)}. Confirmer s'il s'agit de quelqu'un ou d'autre chose"
            )
        code = f"{registre}-{secrets.token_hex(6)}"
        valeurs = {k: v for k, v in valeurs.items() if v not in (None, "")}
        self._noter(jour, INSCRIPTION, code, auteur, valeurs=_coder(valeurs), depuis=(depuis or jour).isoformat())
        return code

    def changer(self, jour: date, fiche: str, valeurs: dict, auteur: str, motif: str, depuis: date | None = None) -> None:
        """New values, true from `depuis`. To correct a mistake, give the day the wrong value started."""
        type_, depuis = self._type_de(fiche), depuis or jour
        if not valeurs or not motif.strip():
            raise Irregularite("Un changement dit lequel, et pourquoi")
        connus = {c.code: c for c in type_.champs}
        fautes = [f"Champ inconnu : {c}" for c in sorted(set(valeurs) - set(connus))]
        if fautes := fautes + [e for c, v in valeurs.items() if c in connus and (e := connus[c].erreur(v))]:
            raise Irregularite(". ".join(fautes))
        debut, fin = self._bornes(fiche)
        if depuis < debut or (fin and depuis >= fin):
            raise Irregularite(f"Le {depuis:%d/%m/%Y}, cette fiche n'est pas active")
        self._verifier_uniques(fiche.rpartition("-")[0], valeurs, sauf=fiche)
        valeurs = {k: None if v == "" else v for k, v in valeurs.items()}
        self._noter(jour, CHANGEMENT, fiche, auteur, valeurs=_coder(valeurs), depuis=depuis.isoformat(), motif=motif)

    def clore(self, jour: date, fiche: str, auteur: str, motif: str, le: date | None = None) -> None:
        """A death, a dissolution, a sale: the record stays readable, its links end, and the time before erasure starts."""
        self._type_de(fiche)
        le = le or jour
        debut, fin = self._bornes(fiche)
        if fin:
            raise Irregularite("Cette fiche est déjà close")
        if le < debut or not motif.strip():
            raise Irregularite("Une clôture dit pourquoi, et suit l'ouverture de la fiche")
        self._noter(jour, CLOTURE, fiche, auteur, le=le.isoformat(), motif=motif)

    def lier(
        self, jour: date, type_: str, de: str, vers: str, auteur: str, depuis: date | None = None, valeurs: dict | None = None
    ) -> str:
        if type_ not in self.regles.liens:
            raise Irregularite(f"Lien inconnu : {type_}. Prévus : {', '.join(self.regles.liens)}")
        regle, valeurs, depuis = self.regles.liens[type_], valeurs or {}, depuis or jour
        for fiche, permis in ((de, regle.de), (vers, regle.vers)):
            self._type_de(fiche)
            if fiche.rpartition("-")[0] not in permis:
                raise Irregularite(f"« {regle.nom} » ne relie pas cette fiche : {fiche}")
            debut, fin = self._bornes(fiche)
            if depuis < debut or (fin and depuis >= fin):
                raise Irregularite(f"Le {depuis:%d/%m/%Y}, la fiche {fiche} n'est pas active")
        if fautes := erreurs(regle.champs, valeurs):
            raise Irregularite(". ".join(fautes))
        for autre in self._liens_de(de):
            if autre.type == type_ and autre.de == de and (autre.fin is None or autre.fin > depuis):
                if autre.vers == vers:
                    raise Irregularite("Ce lien existe déjà")
                if regle.un_seul:
                    raise Irregularite(f"« {regle.nom} » : un seul à la fois. Mettre fin d'abord à {autre.code}")
        code = f"lien-{secrets.token_hex(6)}"
        self._noter(jour, LIEN, code, auteur, type=type_, de=de, vers=vers, valeurs=_coder(valeurs), depuis=depuis.isoformat())
        return code

    def delier(self, jour: date, lien: str, auteur: str, motif: str, le: date | None = None) -> None:
        """`le` is the first day without the link."""
        trouve, le = self._lien(lien), le or jour
        if trouve is None:
            raise Irregularite(f"Lien introuvable : {lien}")
        if trouve.fin is not None:
            raise Irregularite(f"Ce lien a pris fin le {trouve.fin:%d/%m/%Y}")
        if le < trouve.depuis or not motif.strip():
            raise Irregularite("La fin d'un lien dit pourquoi, et suit son début")
        self._noter(jour, FIN_DE_LIEN, lien, auteur, le=le.isoformat(), motif=motif)

    def effacer(self, jour: date, fiche: str, auteur: str, demande: bool = False) -> None:
        """Forget what a closed record and its links say. Before the end of the time it is kept, only if asked to."""
        self._type_de(fiche)
        fin = self._bornes(fiche)[1]
        if fin is None:
            raise Irregularite("Clore la fiche avant de l'effacer")
        limite = self._effacable_le(fiche)
        if not demande and (limite is None or jour < limite):
            quand = f"jusqu'au {limite - timedelta(days=1):%d/%m/%Y}" if limite else "sans limite"
            raise Irregularite(f"Cette fiche se conserve {quand}, sauf demande de la personne")
        codes = [fiche, *(x.code for x in self._liens_de(fiche))]
        raison = "demande" if demande else "fin de conservation"
        self._noter(jour, EFFACEMENT, fiche, auteur, codes=codes, raison=raison)
        self._oublier(codes)

    def _oublier(self, codes: list[str]) -> None:
        for code in codes:
            for e in self._par_code[code]:
                if e["genre"] != EFFACEMENT:
                    self.contenus.pop(e["rang"], None)

    # --- Reading

    @property
    def tete(self) -> str:
        """The fingerprint to publish elsewhere: it vouches for the whole register."""
        return self.journal[-1]["empreinte"] if self.journal else ORIGINE

    def _registre(self, registre: str):
        if registre not in self.regles.registres:
            raise Irregularite(f"Registre inconnu : {registre}. Prévus : {', '.join(self.regles.registres)}")
        return self.regles.registres[registre]

    def _evenements(self, code: str, su_le: date | None = None) -> list[tuple[str, dict]]:
        """(kind, content) of what is still known about a record or a link, as known at the end of a day."""
        return [
            (e["genre"], self.contenus[e["rang"]])
            for e in self._par_code.get(code, ())
            if e["rang"] in self.contenus and (su_le is None or e["jour"] <= su_le.isoformat())
        ]

    def _type_de(self, fiche: str):
        genres = [g for g, _ in self._evenements(fiche)]
        if EFFACEMENT in genres:
            raise Irregularite("Cette fiche est effacée")
        if INSCRIPTION not in genres:
            raise Irregularite(f"Fiche introuvable : {fiche}")
        return self._registre(fiche.rpartition("-")[0])

    def _bornes(self, fiche: str, su_le: date | None = None) -> tuple[date, date | None] | None:
        debut = fin = None
        for genre, c in self._evenements(fiche, su_le):
            if genre == INSCRIPTION:
                debut = date.fromisoformat(c["depuis"])
            elif genre == CLOTURE:
                fin = date.fromisoformat(c["le"])
        return (debut, fin) if debut else None

    def etat(self, fiche: str, jour: date) -> str:
        if any(g == EFFACEMENT for g, _ in self._evenements(fiche)):
            return EFFACEE
        self._type_de(fiche)
        debut, fin = self._bornes(fiche)
        return A_VENIR if jour < debut else CLOSE if fin and jour >= fin else ACTIVE

    def historique(self, fiche: str, su_le: date | None = None) -> list[tuple[date, dict]]:
        """Every state of a record with the day it starts, corrections applied."""
        champs = self._type_de(fiche).champs
        changements = [c for g, c in self._evenements(fiche, su_le) if g in (INSCRIPTION, CHANGEMENT)]
        etats: dict[str, dict] = {}
        valeurs: dict = {}
        for c in sorted(changements, key=lambda c: c["depuis"]):  # a stable sort: on the same day, the last one learned wins
            valeurs = {k: v for k, v in (valeurs | c["valeurs"]).items() if v is not None}
            etats[c["depuis"]] = valeurs
        return [(date.fromisoformat(d), _decoder(champs, v)) for d, v in etats.items()]

    def lire(self, fiche: str, jour: date, su_le: date | None = None) -> dict:
        """What is true on `jour`, as known today, or as it was known at the end of `su_le`."""
        etats = [v for d, v in self.historique(fiche, su_le) if d <= jour]
        if not etats:
            raise Irregularite(f"Rien n'est connu de cette fiche au {jour:%d/%m/%Y}")
        return etats[-1]

    def fiches(self, registre: str, jour: date) -> dict[str, dict]:
        """The active records of a register that day."""
        self._registre(registre)
        codes = [c for c in self._par_code if c.rpartition("-")[0] == registre and self.etat(c, jour) == ACTIVE]
        return {c: self.lire(c, jour) for c in codes}

    def chercher(self, registre: str, jour: date, texte: str) -> list[str]:
        cherche = _aplatir(texte)
        return [c for c, v in self.fiches(registre, jour).items() if any(cherche in _aplatir(x) for x in v.values())]

    def _connues(self, registre: str) -> list[str]:
        codes = (c for c in self._par_code if c.rpartition("-")[0] == registre)
        return [c for c in codes if any(g == INSCRIPTION for g, _ in self._evenements(c))]

    def ressemblantes(self, registre: str, valeurs: dict) -> list[str]:
        """Records that once had the same values, closed ones too, in every field that makes two records look alike."""
        champs = self._registre(registre).ressemblance
        if not champs or any(valeurs.get(c) in (None, "") for c in champs):
            return []
        cherche = [_aplatir(valeurs[c]) for c in champs]
        return [
            f
            for f in self._connues(registre)
            if any([_aplatir(v.get(c, "")) for c in champs] == cherche for _, v in self.historique(f))
        ]

    def _verifier_uniques(self, registre: str, valeurs: dict, sauf: str | None = None) -> None:
        type_ = self._registre(registre)
        for c in type_.champs:
            if c.code in type_.uniques and valeurs.get(c.code) not in (None, ""):
                for f in self._connues(registre):
                    if f != sauf and any(v.get(c.code) == valeurs[c.code] for _, v in self.historique(f)):
                        raise Irregularite(f"« {c.nom} » : déjà porté par {f}")

    def _lien(self, code: str, su_le: date | None = None) -> Lien | None:
        """A link ends when it is ended, or when either record is closed."""
        contenu, fins = None, []
        for genre, c in self._evenements(code, su_le):
            if genre == LIEN:
                contenu = c
            else:
                fins.append(date.fromisoformat(c["le"]))
        if contenu is None or contenu.get("type") not in self.regles.liens:
            return None
        fins += [b[1] for f in (contenu["de"], contenu["vers"]) if (b := self._bornes(f, su_le)) and b[1]]
        valeurs = _decoder(self.regles.liens[contenu["type"]].champs, contenu["valeurs"])
        depuis = date.fromisoformat(contenu["depuis"])
        return Lien(code, contenu["type"], contenu["de"], contenu["vers"], depuis, min(fins, default=None), valeurs)

    def _liens_de(self, fiche: str, su_le: date | None = None) -> list[Lien]:
        liens = (self._lien(c, su_le) for c in self._par_code if c.startswith("lien-"))
        return [x for x in liens if x and fiche in (x.de, x.vers)]

    def liens(self, fiche: str, jour: date, type_: str | None = None, su_le: date | None = None) -> list[Lien]:
        """The links of a record that hold that day, in both directions."""
        self._type_de(fiche)
        return [
            x
            for x in self._liens_de(fiche, su_le)
            if type_ in (None, x.type) and x.depuis <= jour and (x.fin is None or jour < x.fin)
        ]

    # --- Keeping no longer than needed

    def _effacable_le(self, fiche: str) -> date | None:
        fin, delai = self._bornes(fiche)[1], self._registre(fiche.rpartition("-")[0]).conservation
        return delai.fin(fin) if fin and delai else None

    def a_effacer(self, jour: date) -> list[str]:
        """Closed records whose time is over. Nothing is erased by itself: someone has to do it, and it shows."""
        codes = [c for registre in self.regles.registres for c in self._connues(registre)]
        return [c for c in codes if (limite := self._effacable_le(c)) and limite <= jour]

    # --- Checking and keeping

    def verifier(self, tete: str | None = None) -> list[str]:
        """What shows that the registers were altered. `tete` is the last fingerprint published elsewhere."""
        fautes, precedente = [], ORIGINE
        effaces = {c for e in self.journal if e["genre"] == EFFACEMENT for c in self.contenus.get(e["rang"], {}).get("codes", ())}
        for rang, e in enumerate(self.journal, 1):
            corps = {k: v for k, v in e.items() if k != "empreinte"}
            if e.get("rang") != rang or e.get("precedente") != precedente or e.get("empreinte") != empreinte(corps):
                fautes.append(f"Écriture {rang} : elle a été modifiée, ou ne suit pas la précédente")
            contenu, oubliee = self.contenus.get(rang), e["genre"] != EFFACEMENT and e["code"] in effaces
            if contenu is None and not oubliee:
                fautes.append(f"Écriture {rang} : son contenu a disparu sans avoir été effacé dans les règles")
            elif contenu is not None and oubliee:
                fautes.append(f"Écriture {rang} : son contenu devait être effacé")
            elif contenu is not None and empreinte(contenu) != e["scelle"]:
                fautes.append(f"Écriture {rang} : son contenu a été modifié")
            precedente = e.get("empreinte")
        if self.contenus.keys() - {e["rang"] for e in self.journal}:
            fautes.append("Des contenus ne correspondent à aucune écriture")
        if tete is not None and tete != ORIGINE and tete not in {e.get("empreinte") for e in self.journal}:
            fautes.append("L'empreinte publiée ne figure plus dans le journal : la fin a été coupée ou réécrite")
        return fautes

    def ecrire(self, chemin: Path) -> None:
        """Written beside, then swapped in, so that a power cut leaves the old file or the new one."""
        tout = {"journal": self.journal, "contenus": self.contenus}
        provisoire = chemin.with_name(chemin.name + ".nouveau")
        provisoire.write_text(json.dumps(tout, ensure_ascii=False, indent=1), encoding="utf-8")
        provisoire.replace(chemin)


def lire_registres(chemin: Path, regles: ReglesRegistres) -> Registres:
    brut = json.loads(chemin.read_text(encoding="utf-8"))
    registres = Registres(regles, brut["journal"], {int(k): v for k, v in brut["contenus"].items()})
    if fautes := registres.verifier():
        raise Irregularite(f"Registres altérés. {fautes[0]}")
    return registres
