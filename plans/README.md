# plans

One recovery plan per file: its measures, their amounts and their calendar. `python lancer.py plans` runs them all under
every school of thought; add a world of `hypotheses/mondes/` to see them in a rate shock, a recession or a crisis.

| Setting | What it does |
|---|---|
| `nom`, `hypothese`, `ecrite_le` | required: the plan, and what is expected of it |
| `[[mesures]]` `levier` | one of `hypotheses/leviers.toml` |
| `montant` | points of GDP that improve the balance, before any effect on activity; negative spends more or taxes less. Years for `age` |
| `debut`, `annees` | first year, and years to reach the full amount in equal steps |
| `fin` | last year of a temporary measure |

The hypotheses of the first five plans were written after similar trials had been run, so they are not blind predictions.
Those of `transition` and `reindustrialisation` were written before any run. The first was half wrong: emissions do fall under
every school, but the debt ends slightly lower than without a plan under five of the seven.
