# generations

Pensions, care, school and debt from 2025 to 2070, and which generation pays for each way out. Each age works, receives and pays as
that age does today, moved by a few choices; Insee's population projections do the rest.

```
python lancer.py generations                              # until 2070, if nothing changes
python lancer.py generations issues                       # eight ways to bring the debt back to its level of 2025, and who pays
python lancer.py generations age=1 cotisations=0.5        # several levers at once
python lancer.py generations population=fecondite_basse productivite=1
python lancer.py generations comptes                      # what each generation still receives and pays
python lancer.py generations sensibilites
python lancer.py generations choix                        # the 13 choices, their ranges and sources
python lancer.py generations controles                    # against published projections
```

- `modele.py`: work, pensions, spending, revenue and debt, by age and year.
- `lecture.py`: accounts by year of birth, size of each lever, published figures.
- Data in `packs/fr/generations/`: seven population projections, and profiles by age retyped from their publishers.
- `python lancer.py reforme <file>` ends with the same reading of a reform: who wins and loses by year of birth, and the debt of 2070. The
  simulator page shows the same (`python lancer.py ecran`), from the effect of one point of GDP of each measure.

A pension follows its generation: granted at a level that slips behind wages (`decrochage`), then indexed on prices. Levers rise over
ten years from 2028.

## How far to trust it

23 of 25 published figures are found, leaving out three used to set two of the choices. What fails:

- pensions in 2070: 16.2 % of GDP against 15.3 for the COR (they agree until 2045);
- the under 25 receive more here, net, than in the transfer accounts shown to the COR: common services are shared equally by head.

Of the three figures used for setting, the average pension of 2055 is still 1.7 points too low.

It is accounting, not behaviour. Taxes and spending never change activity; only a later retirement does, by keeping people at work.
Use the circuit and the DSGE for what follows. The past is not in the accounts of each generation, and both sexes, all incomes and all
occupations are averaged: a later retirement does not weigh the same on everyone. Several profiles are drawn between published points,
and `profils.toml` says which.
