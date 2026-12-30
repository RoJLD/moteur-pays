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
- A carbon tax and aid to industry are read by study, like every measure. A school also names the study that says how far a
  carbon tax cuts emissions. Aid to industry rests on few studies: the research tax credit in France, scaled up from 0.19
  point of GDP, and misplaced aid in China.
- **A shock may mix several measures.** Mésange 2026 and ThreeME publish "public spending" as a whole, about half of it cash benefits.
  The effect of public services alone is deduced from it, the other parts taken out: `melange` in `etudes.toml`. Until 2026-12-30 three
  schools (New Keynesian, ecological, industrial policy) read the whole as public services, which understated them in the first years.
- Values were read on 2026-12-26, and on 2026-12-28 for carbon and industry, in the documents linked, through an automatic extraction of their tables. Reread the
  table before quoting a value elsewhere.
- Steps of a plan add up. A large plan in a weak economy probably costs more than the sum of its parts.
