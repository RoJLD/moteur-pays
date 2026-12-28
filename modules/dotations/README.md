# Grants shared among many

Who gets what, member by member, and who gains or loses when an envelope moves. For France, the general operating grant of
the State to each commune in 2025.

```
python lancer.py dotations                    # 500 million euros move from the flat grant to the equalising ones
python lancer.py dotations commune=Angers     # one commune: what it gets, and what the scenario changes
python lancer.py dotations controles          # the three checks
```

`repartition.py` knows no country and no grant. `packs/fr/dotations/niveau.toml` names the kinds, the accounts each is
written on and the sizes to read communes by; a scenario of `scenarios/dotations/` says which envelope moves, and by how
much.

An envelope moves in proportion to what each gets today. **The legal formula is not computed**: it needs the criteria the
interior ministry publishes for each commune (wealth, income, road length, pupils, social housing), whose site cannot be
reached from here. So nobody enters a grant or leaves it, and the guarantees and ceilings that slow real changes are not in.

## What the first run gave

34 853 communes, 12.6 billion euros: 6.60 of flat grant, 4.95 of rural and urban solidarity, 0.75 of national equalisation.
Twenty more, with no inhabitants or no receipts published, share 1.1 million and are left out.

Written before the run, when only the totals were known. **Two parts of six held.**

- 40 to 60 % of communes lose: yes, 56 %.
- Fewer than a hundred lose more than 1 % of their current receipts: **no, 1 277**, most of them very small.
- Communes under 2 000 inhabitants gain together: **no**, they lose 4 million, and those under 200 lose most, 0.19 %.
- Those of 2 000 to 9 999 lose: **no**, they gain 11 million.
- Those of 10 000 and more gain: **no**, they lose 7 million, because the 42 largest lose 27.
- Half of what is gained goes to fewer than 300 communes: yes, 131.

What it shows: the 500 million mostly come back to those they were taken from, and 187 change hands. Moving money towards
the equalising grants helps the middle sizes and a hundred poorer towns; it takes from the largest cities and from the
smallest villages, whose flat grant for each inhabitant is high.

## Checks

1. **Addition.** Communes one by one, those left out included, give the total frozen in `packs/fr/local`.
2. **Conservation.** What all gain and lose adds up to what the envelopes move by.
3. **No change.** With envelopes that do not move, nobody gains or loses.

## Limits

One year, main budgets, as paid. Groupings of communes get a part of the same grant, read in `modules/etages`, not here.
Inhabitants are those of the ministry of finance's individual accounts. Nobody reacts.
