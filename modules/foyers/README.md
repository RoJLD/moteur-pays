# foyers

What a change of tax or benefit rules costs the public purse, and how many households gain or lose.

```
python lancer.py cout                                      # official costings beside what this model finds
python lancer.py cout reformes/regles/prime-doublee.toml   # one change
python lancer.py pauvrete reformes/regles/prime-doublee.toml   # what it does to poverty and inequality
python lancer.py pauvrete controles                        # beside what holders of the real survey publish
python -m modules.foyers.construire                        # draw and weight the sample again, then read the gaps it prints
```

Household surveys are confidential, so the sample is made here: 4,109 invented households, weighted until about 110 published
totals are found again (incomes by bracket, families, recipients of each benefit, marginal tax rates). Nobody in it is real.
Totals and their sources are in `packs/fr/foyers/marges.toml`, guesses in `hypotheses/foyers.toml`.

A reform in `reformes/` that names `regles` gets this cost added to its measures, in points of GDP and constant afterwards, so
activity, debt and household groups follow.

## How far to trust it

Six official costings are replayed. They do not enter the weights, but they were seen while the model was being written.
Five come within 25 %: the benefits ones within 25, often 2. **One fails**: the rise of the prime d'activité of April 2026 has 4.1
million winners here against 2.8 million published, though its cost is right. Read the number of winners as an upper bound.

Known gaps:

- Tax before credits is about 7 % above the published figure, and poor tax households have 9 % too much income.
- RSA paid to couples with children is about 40 % too low; the total is right within 6 %.
- Not covered: housing aid, disability benefits, unemployment insurance, local aid, tax credits, civil servants' contributions.
- Nobody reacts: same jobs, gross wages and habits. A cut in employers' contributions is all theirs on day one.
- Take-up of a benefit is a fixed share by family and amount. A reform that simplifies claims is not seen.

## Poverty and inequality

The sample alone would find 18 % of people poor, because it lacks housing aid, disability benefits, savings nobody taxes and the
adults who pool their incomes. So it only says who stands where among families of the same kind. Standards of living themselves are read
at the same rank in the tables Insee publishes from its survey of 2024 (`packs/fr/foyers/niveaux.toml`), then moved by the reform.

**7 of 14 checks hold**, within a quarter or what rounding hides. Tolerances were set after a first look at the results.

- **Today**: 15.1 % of people are poor here, 15.4 % published. The Gini index is 0.309 against 0.302. Both largely follow from the
  tables used.
- **A small change**: Insee simulated the cut of the prime d'activité of April 2025 on the real survey. Here the four poorest tenths lose
  27, 43, 49 and 50 € a year, against 20, 50, 50 and 50. The fifth and sixth lose 44 and 29, against 20 and 10: too much. Poverty rises
  by 0.16 point, against 0.1.
- **A large one fails**: removing the prime d'activité raises poverty by 2.3 points, against 1.4 published by Drees for 2022.
  Read a large change as a direction, not as a number.

What the real survey would add, and this does not have:

- Who lives with whom: a fifth to a quarter of the prime d'activité goes to adults hosted by others. It is spread evenly here.
- Rare cases, such as a disabled parent alone. Crossings that Insee does not publish are supposed, not observed.
- Those who do not claim a benefit are ranked as if they got the average of it.
- Overseas departments, students living alone and households of several families are not in these tables or not in the sample.

The simulator page moves the same levels of living for the rules changed there (`python lancer.py ecran`).
