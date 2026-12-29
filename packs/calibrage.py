"""Copy the outlook of the OECD and the IMF from a country's extracts into the files the model reads.

`calibrage.toml` holds the projection's assumptions and `publies.toml` the figures to compare with. Where their `source`
names the OECD's or the IMF's extract, the values are recomputed here, so that new extracts reach the projection. All the
rest, France's calibration included, is read by people on the publishers' pages and never touched.
"""

import re
import tomllib
from pathlib import Path

ICI = Path(__file__).parent
PAYS = ("br", "de", "it", "jp", "kr", "us")
MOIS = r"\w+ \d{4}"


def _arrondi(x: float) -> str:
    return f"{round(x, 1) + 0.0:.1f}"  # + 0.0 turns -0.0 into 0.0


def croissance_fmi(fmi: dict[str, dict[int, float]], depuis: int) -> float:
    """Mean yearly growth of GDP in value the IMF expects from `depuis` to its last year, in %.

    The DataMapper gives no GDP in national currency, but its two factors: GDP in international dollars and the currency's
    conversion rate. Adding consumer prices to growth in volume would not do: GDP has its own prices, which in Italy rise
    less. The mean over several years also drowns the rounding of the conversion rate, published to three decimals.
    """
    pib = {a: v * fmi["PPPEX"][a] for a, v in fmi["PPPGDP"].items() if a in fmi["PPPEX"]}
    fin = max(pib)
    return 100 * ((pib[fin] / pib[depuis]) ** (1 / (fin - depuis)) - 1)


def attendu(ocde: dict[str, dict[int, float]], fmi: dict[str, dict[int, float]], debuts: dict[str, int]) -> dict:
    """Each section's values by year, in %. `debuts` gives the first year of each section, which nobody moves here."""
    pib, fin = ocde["GDP"], max(ocde["GDP"])
    croissance = {a: 100 * (pib[a] / pib[a - 1] - 1) for a in pib if a - 1 in pib}
    croissance[fin + 1] = croissance_fmi(fmi, fin)
    series = {
        "deficit_vise": {a: -v for a, v in fmi["GGXCNL_NGDP"].items()},
        "croissance_nominale": croissance,
        "taux_long": ocde["IRL"],
        "taux_court": ocde["IRS"],
    }
    # A rate the OECD does not forecast for this country is written by people, like France's calibration.
    return {nom: {a: v for a, v in sorted(s.items()) if a >= debuts[nom]} for nom, s in series.items() if s}


def recaler_calibrage(texte: str, ocde: dict, fmi: dict, edition_ocde: str, edition_fmi: str) -> str:
    """The calibration file with its values and the editions it quotes brought up to date; comments stay."""
    k = tomllib.loads(texte)
    noms = ("deficit_vise", "croissance_nominale", "taux_long", "taux_court")
    valeurs = attendu(ocde, fmi, {n: min(int(a) for a in k[n] if a.isdigit()) for n in noms})
    for nom, serie in valeurs.items():
        lignes = "".join(f"{a} = {_arrondi(v)}\n" for a, v in serie.items())
        texte, n = re.subn(
            rf"(^\[{nom}\][^\n]*\n)(?:\d{{4}} = [^\n]*\n)+", lambda m, x=lignes: m[1] + x, texte, flags=re.MULTILINE
        )
        if n != 1:
            raise ValueError(f"[{nom}] is not a header followed by its years")
    debut, fin = min(valeurs["croissance_nominale"]), max(ocde["GDP"])
    texte = re.sub(r"\d{4} à \d{4} : OCDE", f"{debut} à {fin} : OCDE", texte)
    texte = re.sub(r"moyenne de \d{4} à \d{4} selon", f"moyenne de {fin + 1} à {max(fmi['PPPGDP'])} selon", texte)
    texte = re.sub(r"Perspectives n° \d+", f"Perspectives n° {edition_ocde}", texte)
    return re.sub(rf"économie mondiale, {MOIS}", f"économie mondiale, {edition_fmi}", texte)


def recaler_publies(texte: str, fmi: dict, edition_fmi: str) -> str:
    """The figures quoted from the IMF's DataMapper, at its current edition. The model's tolerance is not here."""
    blocs = re.split(r"(?m)^(?=\[)", texte)
    for i, bloc in enumerate(blocs):
        source = re.search(rf"FMI, {MOIS} : https://www\.imf\.org/external/datamapper/(\w+)", bloc)
        annee = re.search(r'(?m)^(?:annee|periode) = "?(\d{4})"?', bloc)
        if not source or not annee:
            continue
        v = fmi[source[1]][int(annee[1])]
        v = -v if source[1] == "GGXCNL_NGDP" else v  # a balance there, a deficit here
        bloc = re.sub(r"(?m)^(valeur|ratio) = [-\d.]+", lambda m, v=v: f"{m[1]} = {_arrondi(v)}", bloc)
        blocs[i] = re.sub(rf"FMI, {MOIS} :", f"FMI, {edition_fmi} :", bloc)
    return "".join(blocs)


def recaler(code: str) -> dict[Path, str]:
    """The files of one country as its extracts now have them. Nothing is written."""
    from modules.dette_publique.scenarios import charger_pack

    pack = charger_pack(code)
    p = getattr(pack, "OCDE", pack.PACK)
    ocde = {m: p._serie("perspectives", MEASURE=m) for m in ("GDP", "IRL", "IRS")}
    fmi = {m: p._serie("fmi", MEASURE=m) for m in ("GGXCNL_NGDP", "GGXWDG_NGDP", "PPPGDP", "PPPEX")}
    titres = {nom: f["titre"] for nom, f in p.manifeste().items()}
    edition_ocde = re.search(r"n° (\d+)", titres["perspectives"])[1]
    edition_fmi = re.search(rf"économie mondiale, ({MOIS})", titres["fmi"])[1]
    calibrage, publies = (ICI / code / f"{nom}.toml" for nom in ("calibrage", "publies"))
    return {
        calibrage: recaler_calibrage(calibrage.read_text(encoding="utf-8"), ocde, fmi, edition_ocde, edition_fmi),
        publies: recaler_publies(publies.read_text(encoding="utf-8"), fmi, edition_fmi),
    }


if __name__ == "__main__":
    for pays in PAYS:
        for chemin, texte in recaler(pays).items():
            if texte != chemin.read_text(encoding="utf-8"):
                chemin.write_text(texte, encoding="utf-8", newline="\n")
                print(chemin.relative_to(ICI))
