# Common goods

What no country owns and every country draws on. The first one is the carbon budget: the CO2 that can still be emitted
before a temperature is crossed. Oceans and health can follow the same way: a table of who uses how much a year, and what
is left before each threshold, both in `packs/monde/`.

```
python lancer.py biens_communs                                               # the six countries cut 5 % a year
python lancer.py biens_communs scenarios/biens_communs/climat-france-seule.toml  # France cuts alone
python lancer.py biens_communs scenarios/biens_communs/climat-tous.toml          # everyone cuts
```

A scenario of `scenarios/biens_communs/` names the good, the countries, and who cuts its use by how much a year from when.
Whoever is not named is the rest of the world: what is left of the world's total, international transport included. It can
make an effort too, under `[effort.RDM]`, and `[effort.tous]` gives the same effort to everyone.

`reserve.py` holds the arithmetic and knows neither the good nor its users. Everyone's use is held at the level of the last
measured year unless the scenario cuts it: no growth, no trend, no link with the countries' activity, and no cost of
cutting. Emissions are counted where they are released, not where the goods are bought.

## What the three scenarios gave

Emissions of 2025: 43.3 billion tonnes of CO2, of which France 0.5 %, the six countries together 17.6 %. Held there, the
budgets left at the start of 2026 last 3.9, 12.1 and 24.3 years for 1.5, 1.7 and 2 °C; the Global Carbon Project publishes
"roughly 4, 12 and 25 years". Its page gives no probability of staying under each temperature for these amounts.

| A cut of 5 % a year from 2027 by | 1.5 °C, held: December 2029 | 1.7 °C, held: February 2038 | 2 °C, held: May 2050 |
|---|---|---|---|
| France alone | the same day | 5 days later | 18 days later |
| The six countries | 18 days later | 7 months later | 2.0 years later |
| Everyone | 4 months later | 6.0 years later | not before 2101 |

The three hypotheses were written before the first run, with orders of magnitude worked by hand, and held: under a month
for France alone on 2 °C; under 3 years on 2 °C and under 2 months on 1.5 °C for the six; for everyone, 2 °C kept until
2100, 1.7 °C crossed between 2040 and 2046, 1.5 °C crossed before 2031.

## Sources

- Emissions: Our World in Data, after the Global Carbon Budget 2026, fossil fuels and land-use change, frozen by
  `python -m packs.monde.extraire emissions`. The repository it comes from is archived since November 2026.
- Budgets left: Global Carbon Project, "Key Targets 2025", https://globalcarbonbudget.org/key-targets-2025. They are
  counted from January 2026 and come from the 2025 edition, one edition before the emissions.
