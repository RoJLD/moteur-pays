"""Refresh the United States' frozen extracts: `python -m packs.us.extraire`."""

import json
from collections import defaultdict

from packs.ocde import LICENCES, rafraichir, telecharger
from packs.us.pack import DOSSIER

DBNOMICS = "https://api.db.nomics.world/v22/series/BEA"
TRESOR = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/debt/mspd/mspd_table_3_market"
LONGS = ("Notes", "Bonds", "Inflation-Protected Securities", "Floating Rate Notes")


def bea(titre: str, *series: str) -> tuple[list, dict]:
    observations = []
    for s in series:
        d = json.loads(telecharger(f"{DBNOMICS}/{s}-A?observations=1"))["series"]["docs"][0]
        code = s.split("/")[1]
        observations += [
            (f"SERIE={code}", p, f"{v:.0f}") for p, v in zip(d["period"], d["value"], strict=True) if p >= "2009" and v != "NA"
        ]
    return observations, {
        "titre": titre,
        "source": "BEA, comptes nationaux (NIPA), via DBnomics",
        "producteur": "BEA",
        "licence": LICENCES["BEA"],
        "url": " ".join(f"{DBNOMICS}/{s}-A" for s in series),
    }


def echeances(date: str) -> tuple[list, dict]:
    """Long marketable securities by year of maturity, in M USD: the security-by-security table, added up."""
    url = f"{TRESOR}?filter=record_date:eq:{date}&page[size]=5000"
    reponse = json.loads(telecharger(url))
    if reponse["meta"]["total-count"] != len(reponse["data"]):
        raise RuntimeError("echeances: the Treasury's answer is not complete")
    total, publie = defaultdict(float), 0.0
    for x in reponse["data"]:
        if x["security_class1_desc"] not in LONGS or x["outstanding_amt"] in ("null", "*"):
            continue
        if x["maturity_date"] != "null":
            total[x["maturity_date"][:4]] += float(x["outstanding_amt"])
        elif x["security_class2_desc"].startswith("Total Treasury"):
            publie += float(x["outstanding_amt"])
    if abs(sum(total.values()) - publie) > 1e-4 * publie:
        raise RuntimeError("echeances: the securities do not add up to the Treasury's own totals")
    return [(f"ECHEANCE={e}", date, f"{v:.1f}") for e, v in total.items()], {
        "titre": "Titres négociables du Trésor émis pour plus d'un an, additionnés par année d'échéance",
        "source": "Trésor américain, Monthly Statement of the Public Debt",
        "producteur": "Trésor américain",
        "licence": LICENCES["Trésor américain"],
        "url": url,
    }


if __name__ == "__main__":
    rafraichir(
        DOSSIER,
        "USA",
        ("pib", "apu", "dette", "flux_dette", "comptes", "financiers", "stocks", "perspectives"),
        {
            "ecart_statistique": bea("Écart statistique entre production et revenu, annuel", "NIPA-T10705/A030RC"),
            "retraites": bea(
                "Intérêts imputés sur les engagements de retraite publics, annuel", "NIPA-T72300/Y282RC", "NIPA-T72400/Y315RC"
            ),
            "echeances": echeances("2025-12-31"),
        },
    )
