"""The tables under a level of the map: what must not be added to its flows, or says how far to trust them.

`avec_panneaux(code, niveau)` adds to a level the field `panneaux`, and the sources they use. A panel is:

    titre, texte, note, source       its words, and the codes of its sources, as in "a+b"
    colonnes                         the headers
    lignes                           rows, one cell a column: a text, an amount in billions of euros, [low, high], or
                                     {t: text, n: node of the level}
    par_annee                        instead of `titre` and `lignes`, when they change with the year: {year: {titre, lignes}}
    resume                           optional: [header, [[name, amount, node or ""], ...]], drawn as bars
    chercher                         optional: the label of the search field

The words, rules and sources come from `packs/fr/a_part/a_part.toml`, the amounts from the extracts beside it.
"""

from collections import defaultdict

from ecran.niveau_monde import poste
from packs.fr.a_part import DOSSIER, reglages, reste_du_monde
from packs.fr.budget_etat import DOSSIER as BUDGET

FINE = "\u202f"


def _entier(x: float) -> str:
    return f"{x:,.0f}".replace(",", FINE)


def _dit(x: float) -> str:
    """An amount in billions of euros, in words."""
    v, unite = (x, "milliard") if abs(x) >= 1 else (x * 1e3, "million")
    texte = f"{abs(v):.1f}".removesuffix(".0").replace(".", ",") if abs(v) < 100 else _entier(abs(v))
    return f"{texte}\u00a0{unite}{'s' * (abs(v) >= 2)} d'euros"


def _pourcent(x: float) -> str:
    return f"{100 * x:.0f}\u00a0%"


def _mots(p: dict, **valeurs) -> dict:
    return {k: p[k].format(**valeurs) for k in ("titre", "texte", "note")} | {
        "source": p["source"], "colonnes": [c.format(**valeurs) for c in p["colonnes"]],
    }  # fmt: skip


def _resume(p: dict, sommes: dict[str, float], noeuds: dict[str, str] | None = None, max_: int = 12) -> list:
    tries = sorted(sommes.items(), key=lambda x: -x[1])
    max_ += len(tries) == max_ + 1  # a single one left is better named than counted
    lignes = [[nom, round(v, 6), (noeuds or {}).get(nom, "")] for nom, v in tries[:max_]]
    if reste := tries[max_:]:
        lignes.append([f"{len(reste)} autres", round(sum(v for _, v in reste), 6), ""])
    return [p["resume"], lignes]


def niches(p: dict) -> dict:
    table, signes = DOSSIER.lire_table("niches"), p["signes"]

    def cellule(texte: str):
        # A sign the source has never used before is shown as it is.
        try:
            return float(texte.replace(" ", "").replace(",", ".")) / 1e3
        except ValueError:
            return signes.get(texte, {"nom": texte})["nom"]

    lignes, par_impot = [], defaultdict(float)
    for x in table:
        montant = cellule(x["montant"])
        if chiffree := isinstance(montant, float):
            par_impot[x["impot"]] += montant
        impot = {"t": x["impot"], "n": n} if (n := p["impots"].get(x["impot"])) else x["impot"]
        mission = x["mission"] if x["mission"][:1] != "#" else p["sans_mission"]  # a broken cell of the source's spreadsheet
        lignes.append((-montant if chiffree else 1.0, [x["nom"], montant, cellule(x["avant"]), impot, mission]))
    mots = _mots(
        p, annee=p["annee"], avant=p["annee"] - 1, total=_dit(sum(par_impot.values())), n=len(table),
        chiffrees=sum(isinstance(li[1], float) for _, li in lignes),
        sans=sum(signes.get(x["montant"], {}).get("sans_montant", False) for x in table),
    )  # fmt: skip
    return mots | {
        "lignes": [li for _, li in sorted(lignes, key=lambda x: x[0])],
        "resume": _resume(p, par_impot, p["impots"]),
        "chercher": p["chercher"],
    }


def associations(p: dict) -> dict:
    postes = BUDGET.toml("programmes.toml")["postes"]

    def programme(code: str) -> str:
        return postes[code]["nom"] if code in postes else p["sans_nom"].format(code=code)

    recus, par_programme = defaultdict(dict), defaultdict(float)
    petites, sans_numero, total = 0, 0.0, 0.0
    for x in DOSSIER.lire_table("associations"):
        montant = float(x["montant"]) / 1e9
        total += montant
        par_programme[programme(x["programme"])] += montant
        if not x["nom"]:
            petites += int(x["nombre"])
            continue
        sans_numero += montant if not x["siren"] else 0.0
        recus[x["siren"], x["nom"]][x["programme"]] = montant
    lignes = []
    for (_, nom), programmes in recus.items():
        premier, n = programme(max(programmes, key=programmes.get)), len(programmes) - 1
        de = p["autres_programmes"].format(programme=premier, n=n, s="s" * (n > 1)) if n else premier
        lignes.append([nom, round(sum(programmes.values()), 6), de])
    lignes.sort(key=lambda x: (-x[1], x[0]))
    mots = _mots(
        p, annee=p["annee"], total=_dit(total), n=_entier(len(lignes)), petites=_entier(petites),
        seuil=f"{_entier(p['seuil'])}\u00a0€", part=_pourcent(sum(x[1] for x in lignes) / total), sans_numero=_dit(sans_numero),
    )  # fmt: skip
    return mots | {"lignes": lignes, "resume": _resume(p, par_programme), "chercher": p["chercher"]}


def fraude(p: dict) -> dict:
    return _mots(p) | {"lignes": [[x["nom"], p["natures"][x["nature"]], x["periode"], x["montant"]] for x in p["lignes"]]}


def mesures(p: dict) -> dict[int, dict[str, tuple[float, float]]]:
    """{year: {line: (balance of payments, national accounts)}}, for the years both publish."""
    sortie: dict[int, dict] = defaultdict(dict)
    for annee in sorted({k[0] for k in reste_du_monde()}):
        for code, x in p["lignes"].items():
            cles = [(s, sens, item) for s, sens, item in (y.split(".") for y in x["bdp"])]
            try:
                bdp = sum(poste(f"{s}.S1.T.{sens}.{item}._Z._Z._Z", annee) for s, sens, item in cles)
                sortie[annee][code] = bdp, reste_du_monde()[annee, *x["comptes"]]
            except KeyError:
                continue
    return dict(sortie)


def expliquer(p: dict, lues: dict[int, dict[str, tuple[float, float]]], annee: int, code: str) -> str:
    """What the gap looks like, read from the figures alone: the rules, in their order, are in the TOML file."""
    r, t = p["regles"], p["textes"]

    def ecart(a: int, c: str) -> float:
        return lues[a][c][0] - lues[a][c][1]

    def accord(a: int) -> bool:
        return abs(ecart(a, code)) <= max(r["accord"], r["accord_part"] * abs(lues[a][code][1]))

    e = ecart(annee, code)
    if accord(annee):
        return t["accord"]
    autre = p["lignes"][code].get("avec")
    if autre in lues[annee] and e * (f := ecart(annee, autre)) < 0:
        part = min(abs(e), abs(f)) / max(abs(e), abs(f))
        if part >= r["compense"]:
            return t["compense"].format(part=_pourcent(part), autre=p["lignes"][autre]["nom"], reste=_dit(abs(e + f)))
    autres = [a for a in sorted(lues) if a != annee and code in lues[a]]
    avant = [a for a in autres if a < annee][-r["recul"] :]
    if len(avant) == r["recul"] and all(map(accord, avant)):
        return t["revision"].format(recul=r["recul"])
    # The first years have too little behind them: the ones that follow speak for them.
    voisines = sorted(autres, key=lambda a: (a > annee, abs(a - annee)))[: r["recul"]]
    if len(voisines) == r["recul"] and all(ecart(a, code) * e > 0 and not accord(a) for a in voisines):
        return t["durable"].format(recul=r["recul"])
    return t["inexplique"]


def ecarts(p: dict) -> dict:
    lues, par_annee = mesures(p), {}
    for annee, lignes in lues.items():
        par_annee[annee] = {
            "titre": p["titre"].format(annee=annee),
            "lignes": [
                [p["lignes"][c]["nom"], round(a, 4), round(b, 4), round(a - b, 4), expliquer(p, lues, annee, c)]
                for c, (a, b) in lignes.items()
            ],
        }
    mots = _mots(p, annee="")
    return {k: v for k, v in mots.items() if k != "titre"} | {"par_annee": par_annee}


LECTEURS = {"niches": niches, "associations": associations, "fraude": fraude, "ecarts": ecarts}


def _source(code: str) -> dict:
    if code in reglages()["sources"]:
        return reglages()["sources"][code]
    x = DOSSIER.manifeste()[code]
    return {k: x[k] for k in ("titre", "producteur", "extrait_le")} | {"url": x.get("url", x["source"])}


def avec_panneaux(code: str, niveau: dict) -> dict:
    siens = {c: p for c, p in reglages()["panneaux"].items() if p["niveau"] == code}
    if not siens:
        return niveau
    codes = {s for p in siens.values() for s in p["source"].split("+")}
    sources = niveau["sources"] | {s: _source(s) for s in sorted(codes - set(niveau["sources"]))}
    return niveau | {"sources": sources, "panneaux": {c: LECTEURS[c](p) for c, p in siens.items()}}
