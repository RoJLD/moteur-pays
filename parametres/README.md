# parametres

One file per set of settings, applied without touching the code or the packs:

```
python lancer.py pays parametres/base-commune.toml
python lancer.py scenarios/hausse-des-taux.toml kr parametres/placements-observes.toml
```

| Setting | What it does |
|---|---|
| `nom`, `raison` | required: what the settings are, and why |
| `perimetre` | `maastricht` (deposits, securities, loans) or `large` (everything owed but pensions); left out, each country keeps its own |
| `[kr.placements]`, `[tous.taux_long]`... | replaces a whole section of `calibrage.toml`, for one country or for all, with its `source` |

The sections are `deficit_vise`, `croissance_nominale`, `taux_long`, `taux_court` and `placements`. The last year given
holds from then on. South Korea only has `large`, Germany and Italy only `maastricht`: the other
one is refused rather than estimated, and comparisons name the countries they leave out.

The checks and their tolerances are not settings: they always judge the countries as calibrated in their packs.
