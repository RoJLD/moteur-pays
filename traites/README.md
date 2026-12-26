# traites

One file per treaty or pledge: who is bound, since when, and to what. `python lancer.py traites` says who keeps it, for the
engine's first six countries only, without Brazil.

**A verdict is not a legal finding.** It compares a published series with the limit in the text. Each promise says in `nuance` what
that leaves out: exceptions, credits bought abroad, a ruling that belongs to someone else.

## A text

`nom`, `source`, `statut` (`traité`, or `engagement politique` when nothing was ratified), an optional `note`, then:

| `[[parties]]` | |
|---|---|
| `etat` | country code; a State that left and came back has two entries |
| `signature`, `ratification` | dates |
| `debut`, `fin` | first day bound, first day no longer bound; without `debut`, the State never joined |

| `[[engagements]]` | |
|---|---|
| `code`, `nom`, `article`, `force` | `obligation` or `objectif`: an obligation is kept or not, an aim is reached or not |
| `pris_le` | when it was promised, if later than the text |
| `parties` | who promised; everyone if left out |
| `commun` | the area measured as a whole when the promise is joint, such as `ue` |
| `mesure`, `sens` | a series of `mesures.toml`, `au_plus` or `au_moins`; without a series, the promise is described and not judged |
| `seuil`, or `reduction` with `base_annee` | the limit itself, or a cut in % from a year; one number, or one per State |
| `debut`, `echeance` or `moyenne` | holds every year from then on; is due that year; is judged on the average of two years and those between |
| `depart`, `base_mesure` | where the line to the target starts; a base counted differently from the target |

Before the due year, a State is ahead or behind a straight line from the start to the target. The line is a convention: no treaty here sets
it. The pace of the last five years and the pace now needed are shown beside it.

## Data

`python -m modules.traites.extraire` refreshes `extraits/`: emissions and aid from the OECD, the balance adjusted for the cycle from the IMF.
Deficits and debts come from the country packs. `saisies/defense.csv` is retyped, each figure with its source: the 2026 NATO table could
not be read directly, so 2025 and 2026 come from pages that quote NATO. Check them before quoting them.
