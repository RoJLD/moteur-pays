# aide_commerce

Development aid, and what bans, tariffs and trade agreements change for a country.

```
python lancer.py aide_commerce                                    # French aid: how much, to whom, what for, the 0.7 % promise
python lancer.py aide_commerce de annee=2019                      # another donor, another year
python lancer.py aide_commerce partenaire=RUS                     # what is sold to, and bought from, one country
python lancer.py aide_commerce scenarios/commerce/mercosur.toml   # a written measure
python lancer.py aide_commerce embargo=RUS                        # stop everything
python lancer.py aide_commerce droits=USA:15 riposte=20           # tariffs, in %
python lancer.py aide_commerce episodes                           # what trade did after five real events
python lancer.py aide_commerce controles
```

- `aide.py`: six donors since 2010, how much of the aid is spent at home, who receives it, what the 0.7 % promise would cost.
- `mesures.py`: a ban or a tariff, by partner and by branch. Lost sales go to `branches`, the whole measure to `equilibre`.
- `episodes.py`: Russia, Brexit, Canada, Japan and the American tariffs of 2025, read afterwards in the trade table.
- `controles.py`: the figures against themselves, the calculation against four studies, the texts against what trade did.

Data are in `packs/aide_commerce/`, reactions in `hypotheses/aide_commerce.toml`, published estimates in
`hypotheses/aide_commerce_publies.toml`, measures in `scenarios/commerce/`. A partner is added in `PARTENAIRES`, then refreshed.

## How far to trust it

6 published results of 14 are found with each study's own reactions, and all have the right sign. Seven of them repeat for Germany and
Italy what two of the studies say of France, so they are not independent.

- The effect of American tariffs on income is found for France, Germany and Italy, for the Austrian central bank. Insee's is found for
  France, and just missed for Germany, −0.26 % against −0.2 %.
- A tariff on medicines costs German pharmacy what the study says. It costs less here in France, 1.8 % of its income against 4.5 %, and
  in Italy: only sales made from France count, not those that go
  through a European neighbour.
- The end of Russian energy costs households a little more than the French council's highest figure, 0.32 % of GDP against 0.30 %.
- For the Mercosur agreement, neither sales nor GDP match the Commission's. Its model covers the whole Union until 2040, and the
  reaction used here is the median by product of the study it cites, not its own table.

Limits:

- Goods only. Services, investment and frozen assets are absent.
- Total jobs are given, so a lost job is always found again elsewhere: the cost shown may be too low.
- No shortage, no rise in world prices, and third countries do not react.
- France, Germany, Italy and the United States have their branches described. For the others, the effect stops at trade.
- `episodes` shows what happened, not what the text caused. French sales to the United States rose in 2025, medicines first.
- Aid by kind of spending for all years, by recipient since 2019. Tied aid stops in 2022.
