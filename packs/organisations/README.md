# organisations

International organisations, described with the countries' own model: institutions, dated relations, a ledger, voting rules.
`python lancer.py organisations` reads them.

| | Members | Budget here | Votes |
|---|---|---|---|
| `onu` | 193, and the Security Council seat by seat until 2028 | regular budget 2026 | General Assembly, Security Council with its veto, Charter |
| `fmi` | 191 | none: members lend a quota, they do not pay | weighted by quota |
| `ue` | 27, and the United Kingdom until 2020 | own resources 2026, what goes in only | qualified majority with the populations of 2026 and 2027, unanimity |
| `otan` | 32 | common budgets 2026 | consensus |
| `omc` | 166 | 2026 | consensus, and the votes the agreement allows without it |

## One organisation

| File | Holds |
|---|---|
| `pack.toml`, `institutions.toml` | as for a country, see `packs/README.md` |
| `membres.csv` | `etat`, `vers` (the organisation or one of its bodies), `debut`, `fin` (first day out) |
| `poids.csv` | `poids`, `etat`, `valeur`, and dates if the weight changes |
| `decisions.toml` | the source of the membership; `[poids.x]`; `[[decisions]]`: which body decides, whose members vote, under which rule |
| `contributions.csv` | the ledger: who pays what |
| `votes/` | rule files, in the format of `regles/votes/` |

`etats.csv` names States and customs territories; the engine's countries keep their codes. A veto is a weight of 1 with a rule that
wants all of it among the votes cast.

## What to know

- **Totals were checked.** Shares add up to 100 % for the UN and NATO, contributions to the published total for the WTO and the EU, to the euro.
- **UN and NATO amounts are computed**, share by share; `pack.toml` says from what.
- **IMF votes are of May 2025**, and come from an article that copied the IMF's table. Its dates are those of the membership in force.
- **UN and WTO accession dates** were read on Wikipedia, not in the organisations' own lists.
- **Bodies decide with every member here.** The IMF's Executive Board votes by groups of countries, which is not described.
- The Security Council needs its five new members each June, the EU its populations each January.
