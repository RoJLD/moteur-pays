# hypotheses

Every contested value has a source, and studies are never averaged: a school names the study it reads.

| File | Holds |
|---|---|
| `etudes.toml` | what each study says a measure does to GDP over the years, and what was done to the published figure |
| `revue.toml` | the other contested values: how rates respond to debt, indexed debt, prices |
| `leviers.toml` | the measures a plan can hold, and what each bears on |
| `ecoles/` | seven schools of thought: for each measure, the study it reads |
| `mondes/` | what happens whatever the plan: rate shock, recession, debt crisis, hyperinflation. Their sizes are chosen, not estimated |
| `generations.toml` | the next 45 years by age; `generations_publies.toml` holds the projections it is held against |
| `faillites.toml` | how firms, customers and banks behave; `faillites_publiees.toml` holds the figures they are held against |
| `equilibre.toml` | how easily buyers, workers and machines turn elsewhere when prices move; `equilibre_publies.toml` holds the figures it is held against |
| `prospective.toml` | long futures: climates, populations, productivities, and the worlds put together from them |
| `multiplicateurs.toml` | the single multiplier of the debt screen, older and simpler |

## How to read them

- **Which study goes with which school is our choice**, not the authors'. It is one line per measure in `ecoles/`.
- **The schools are equal**: neither averaged nor ranked. A range between schools is not a probability.
- The industrial and ecological schools are incomplete, and say so: industries and carbon come with wave 3.
- Values were read on 2026-12-26 in the documents linked, through an automatic extraction of their tables. Reread the
  table before quoting a value elsewhere.
- Steps of a plan add up. A large plan in a weak economy probably costs more than the sum of its parts.
