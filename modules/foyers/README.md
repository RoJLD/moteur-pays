# foyers

What a change of tax or benefit rules costs the public purse, and how many households gain or lose.

```
python lancer.py cout                                      # official costings beside what this model finds
python lancer.py cout reformes/regles/prime-doublee.toml   # one change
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
