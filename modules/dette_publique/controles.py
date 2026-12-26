"""The prototype's four checks. Until all four pass, every output says « maquette non validée »."""

from dataclasses import dataclass, replace

from modules.dette_publique.dynamique import Depart, Reglages, Trajectoire, projeter
from modules.dette_publique.rejeu import rejouer
from modules.dette_publique.scenarios import base, charger_pack
from socle.comptes import erreurs_de_flux, erreurs_de_stocks, erreurs_qui_a_qui

TOLERANCE_PUBLIE = 0.001  # share of GDP, the precision at which the figures are published
TOLERANCE_REJEU = 0.0001  # 0.01 point of GDP
TOLERANCE_RATIO = 0.015  # 1.5 points of GDP, for an order of magnitude
TOLERANCE_CHOC = 0.25


@dataclass(frozen=True)
class Ligne:
    objet: str
    attendu: str
    obtenu: str
    etat: str  # "ok", "echec" or "absent" when the data cannot tell
    note: str = ""


@dataclass(frozen=True)
class Controle:
    nom: str
    lignes: list[Ligne]
    # Where a mismatch comes from: "source" when only published figures are compared, "calcul" when the model is judged.
    origine: str = "source"

    @property
    def etat(self) -> str:
        etats = {x.etat for x in self.lignes}
        return "echec" if "echec" in etats else "partiel" if "absent" in etats else "ok"


def _nombre(x: float, decimales: int = 1) -> str:
    return f"{x:,.{decimales}f}".replace(",", " ").replace(".", ",").replace("-", "−")


def _etat(ecart: float, tolerance: float) -> str:
    return "ok" if abs(ecart) <= tolerance else "echec"


def identites(c, pack) -> Controle:
    attendu = f"écart sous {_nombre(pack.ARRONDI, 0)} M{pack.MONNAIE}"

    def ligne(nom: str, ecarts: dict, note: str = "") -> Ligne:
        if not ecarts:
            return Ligne(nom, attendu, "non publié", "absent", note)
        annee, pire = max(ecarts.items(), key=lambda x: abs(x[1]))
        etat = _etat(pire, pack.ARRONDI)
        detail = "" if etat == "ok" else f", en {annee}, soit {_nombre(100 * abs(pire) / c.apu[annee].pib)} % du PIB"
        return Ligne(nom, attendu, f"{_nombre(abs(pire), 0)} M{pack.MONNAIE} au plus{detail}", etat, note if etat != "ok" else "")

    def pires(erreurs: dict[int, dict], garder) -> dict[int, float]:
        gardees = {a: [v for k, v in e.items() if garder(k)] for a, e in erreurs.items()}
        return {a: max(v, key=abs) for a, v in gardees.items() if v}

    flux = {a: erreurs_de_flux(f, c.ecart_statistique.get(a, 0.0)) for a, f in c.flux.items()}
    qui = {a: erreurs_qui_a_qui(m, c.stocks[a]) for a, m in c.qui_a_qui.items()}
    publie = "Écart présent dans les comptes publiés, montré et jamais corrigé"
    if not c.flux:
        publie = note_flux = "Les comptes des ménages, des entreprises et des banques ne sont pas à la source pour ce pays"
    elif c.flux[max(c.flux)]["S11"].transferts is None:
        note_flux = "Les transferts en capital par secteur ne sont pas à l'OCDE pour ce pays"
    else:
        note_flux = publie
    annees = f", {min(c.flux)} à {max(c.flux)}" if c.flux else ""
    return Controle(
        "Les comptes s'équilibrent",
        [
            ligne(f"Revenus et dépenses de chaque secteur{annees}", pires(flux, lambda k: k.startswith("compte")), note_flux),
            ligne("Somme des soldes des cinq secteurs", pires(flux, lambda k: k == "somme des soldes"), publie),
            ligne("Somme des soldes financiers", pires(flux, lambda k: k == "somme des soldes financiers"), publie),
            ligne("Total possédé et total dû, par instrument", pires({a: erreurs_de_stocks(s) for a, s in c.stocks.items()}, lambda k: True), publie),
            ligne("Ce que chacun détient et ce que chacun doit", pires(qui, lambda k: True), "Le détail de qui prête à qui n'est pas à l'OCDE pour ce pays" if c.flux else note_flux),
            ligne("Crédits venus de l'étranger, total déduit et total publié",
                  {a: sum(m["F4"]["RDM"].values()) - c.stocks[a]["RDM"]["F4"][0] for a, m in c.qui_a_qui.items()}, "Demande le détail de qui prête à qui"),
            ligne("Dette publique par détenteur", {a: sum(d.values()) - c.apu[a].dette for a, d in c.detenteurs.items()}),
        ],
    )  # fmt: skip


def _mesure(c, pack, mesure: str, periode: str) -> tuple[float | None, str]:
    """One figure of the pack, in millions or as a share of GDP, and what to say when the pack does not have it yet."""
    if "-Q" in periode:
        trimestres = pack.dette_trimestrielle()
        dernier = max(trimestres)
        note = (
            f"Dernier trimestre disponible : {dernier.replace('-Q', ' T')}, {_nombre(trimestres[dernier] / 1e3)} Md{pack.MONNAIE}"
        )
        return trimestres.get(periode), note
    x = c.apu[int(periode)]
    if mesure.startswith("solde."):
        return c.sous_secteurs[int(periode)][mesure.removeprefix("solde.")][0], ""
    ratios = {"ratio": x.dette / x.pib, "deficit_ratio": -x.solde / x.pib}
    return ({"deficit": -x.solde, "dette": x.dette, "interets": x.interets, "pib": x.pib} | ratios)[mesure], ""


def chiffres_publies(c, pack) -> Controle:
    lignes = []
    for k in pack.toml("publies.toml")["chiffres"]:
        v, absence = _mesure(c, pack, k["mesure"], k["periode"])
        ratio = k["mesure"].endswith("ratio")
        unite, echelle = ("% du PIB", 0.01) if ratio else (f"Md{pack.MONNAIE}", 1e3)
        attendu = f"{_nombre(k['valeur'])} {unite}"
        if v is None:
            lignes.append(Ligne(k["objet"], attendu, "pas encore à la source", "absent", absence))
        else:
            ecart = v - k["valeur"] * echelle
            etat = _etat(ecart if ratio else ecart / c.apu[max(c.apu)].pib, TOLERANCE_PUBLIE)
            lignes.append(Ligne(k["objet"], attendu, f"{_nombre(v / echelle)} {unite}", etat, k.get("note", "")))
    return Controle("Les chiffres publiés sont retrouvés", lignes)


def rejeu(c, pack) -> Controle:
    annees = rejouer(c.apu, 2015, min(2025, max(c.apu)))
    dernier = annees[-1]
    ratio = f"{_nombre(100 * dernier.observe)} % du PIB"
    ecart = max(abs(a.avec_ajustement - a.observe) for a in annees)
    tolerance, admis, decimales = (TOLERANCE_REJEU, "0,01", 4) if pack.AJUSTEMENT_EXACT else (TOLERANCE_RATIO, "1,5", 1)
    seuls = f"Taux, croissance et soldes seuls donnent {_nombre(100 * dernier.sans_ajustement)} % ; s'y ajoute l'écart entre dette et déficit"
    lignes = [
        Ligne("Écart maximal au ratio publié, une année quelconque", f"{admis} point au plus", f"{_nombre(100 * ecart, decimales)} point",
              _etat(ecart, tolerance)),
        Ligne(f"Ratio de {dernier.annee}", ratio, f"{_nombre(100 * dernier.avec_ajustement)} % du PIB",
              _etat(dernier.avec_ajustement - dernier.observe, tolerance), f"{seuls}, {pack.ORIGINE_AJUSTEMENT}"),
    ]  # fmt: skip
    # The replay only chains published figures. Where the gap between debt and deficit is not published, it is that hole
    # which shows; where it is, any gap would be an error of ours.
    return Controle(f"Le passé est rejoué de 2015 à {dernier.annee}", lignes, "calcul" if pack.AJUSTEMENT_EXACT else "source")


def sur_perimetre(depart: Depart, t: Trajectoire, p: dict) -> tuple[Depart, Trajectoire]:
    """The same country on the narrower debt an outside estimate covers, so that a rate shock compares like with like.

    `dette` is that debt at the starting year, in billions. `ratios` gives instead its share of GDP, in %, in the first and
    in the last projected year: a constant deficit is then found that leads from one to the other.
    """

    def reduit(part: float) -> Depart:
        return replace(
            depart, dette=depart.dette * part, dette_precedente=depart.dette_precedente * part, interets=depart.interets * part
        )

    if "dette" in p:
        return reduit(p["dette"] * 1e3 / depart.dette), t
    premier, dernier = (x / 100 for x in p["ratios"])

    def sur(part: float, deficit: float) -> tuple[Depart, Trajectoire]:
        return reduit(part), replace(t, deficit_vise=(deficit,) * len(t.annees))

    part, bas, haut = 1.0, 0.0, 0.2
    for _ in range(30):
        bas, haut = 0.0, 0.2
        for _ in range(40):
            milieu = (bas + haut) / 2
            bas, haut = (milieu, haut) if projeter(*sur(part, milieu))[-1].ratio < dernier else (bas, milieu)
        part *= premier / projeter(*sur(part, bas))[0].ratio
    return sur(part, bas)


def ordres_de_grandeur(c, pack, nom_pack: str) -> Controle:
    p = pack.toml("publies.toml")
    d, k = p["dette_attendue"], p.get("choc")
    depart, t = base(
        nom_pack, max(k["annee"], d["annee"], pack.toml("calibrage.toml")["projection"]["derniere_annee"]) if k else None
    )
    reference = {a.annee: a for a in projeter(depart, t)}
    dette = reference[d["annee"]].ratio
    if k:
        perimetre = k.get("perimetre")
        if perimetre:
            depart, t = sur_perimetre(depart, t, perimetre)
        choque = {
            a.annee: a for a in projeter(depart, t, Reglages(k["debut"], k["points"] / 100, k.get("croissance", 0.0) / 100))
        }
        sans_choc = {a.annee: a for a in projeter(depart, t)} if perimetre else reference
        avant, apres = sans_choc[k["annee"]], choque[k["annee"]]
        if k["mesure"] == "interets":
            obtenu, unite, decimales = (apres.interets - avant.interets) / 1e3, f"Md{pack.MONNAIE} d'intérêts", 0
        else:
            obtenu, unite, decimales = 100 * (apres.ratio - avant.ratio), "points de PIB de dette", 1
        croissance = f" et {_nombre(k['croissance'])} point de croissance" if "croissance" in k else ""
        choc = Ligne(
            f"Effet de {_nombre(k['points'])} point de taux{croissance} dès {k['debut']}, en {k['annee']}", f"environ {_nombre(k['valeur'], decimales)} {unite}",
            f"{_nombre(obtenu, decimales)} {unite}", _etat(obtenu / k["valeur"] - 1, TOLERANCE_CHOC), k["note"],
        )  # fmt: skip
    else:
        choc = Ligne("Effet d'une hausse des taux", "une estimation publiée", "aucune trouvée", "absent")
    deja_observes = [
        Ligne(f"Dette {a}, projetée puis observée", f"{_nombre(100 * r)} % du PIB", f"{_nombre(100 * reference[a].ratio)} % du PIB",
              _etat(reference[a].ratio - r, TOLERANCE_RATIO))
        for a, r in c.ratios_recents.items()
    ]  # fmt: skip
    return Controle(
        "Les ordres de grandeur extérieurs sont respectés",
        [
            choc,
            *deja_observes,
            Ligne(f"Dette {d['annee']} au fil de l'eau", f"environ {_nombre(d['ratio'], 0)} % du PIB", f"{_nombre(100 * dette)} % du PIB",
                  _etat(dette - d["ratio"] / 100, TOLERANCE_RATIO), d["note"]),
        ],
        "calcul",
    )  # fmt: skip


def controler(nom_pack: str = "fr") -> list[Controle]:
    pack = charger_pack(nom_pack)
    c = pack.charger()
    return [identites(c, pack), chiffres_publies(c, pack), rejeu(c, pack), ordres_de_grandeur(c, pack, nom_pack)]


def mention(controles: list[Controle]) -> str:
    passes = sum(c.etat == "ok" for c in controles)
    if passes == len(controles):
        return "Maquette validée par ses quatre contrôles"
    accord = "contrôle sur {} passe" if passes < 2 else "contrôles sur {} passent"
    return f"Maquette non validée : {passes} {accord.format(len(controles))} entièrement"


def bilan(controles: list[Controle]) -> str:
    """How many mismatches come from the published accounts, and how many from the model."""
    echecs = {o: sum(x.etat == "echec" for c in controles if c.origine == o for x in c.lignes) for o in ("source", "calcul")}
    if not any(echecs.values()):
        return "Aucun écart"

    def dire(n: int, suite: str) -> str:
        return f"{n or 'aucun'} écart{'s' if n > 1 else ''} {suite}"

    return (
        dire(echecs["source"], "entre chiffres publiés")
        + ", "
        + dire(echecs["calcul"], "entre le calcul et une estimation extérieure")
    )
