# territoires

Which of the 96 departments of metropolitan France a reform brings money and jobs to, and which it takes them from.

```
python lancer.py territoires                                      # how the thirteen regions differ today
python lancer.py territoires reforme=reformes/tva-contre-prime.toml
python lancer.py territoires tva=-0.5 prestations:modestes=0.5    # measures written as for `menages`, in points of GDP
python lancer.py territoires fonctionnement=-1                    # fewer public purchases: where jobs go
python lancer.py territoires carbone=100 rendu                    # a carbon tax, what households pay given back to each inhabitant
python lancer.py territoires carbone=100 liste                    # the 96 departments one by one
python lancer.py territoires controles
```

- **Money**, on the first day. Pensions, benefits and taxes go where they are received and paid today (Filosofi 2023). What depends on
  income alone follows the share of each national fifth among inhabitants. A carbon tax follows cars and boilers (census 2022).
- **Jobs**, once work has moved between branches. `equilibre` says which branches grow or shrink; each department has its own mix.

## How far to trust it

- The shares of income, benefits and taxes are those of the regional accounts within 10 % for every region but Corsica, where benefits
  and taxes come out 18 % too high. The tolerance was chosen after a first look at the gaps.
- Households of Paris and its inner suburbs burn 0.54 of the national average per euro of income. Insee publishes 0.52.
- Between 2007 and 2023, the branches present in a department told whether it would do better or worse than the country in 7 cases out
  of 10, and no more: the correlation is about 0.5. Read a direction, not an exact figure.

What it leaves out:

- Overseas departments: Insee publishes this detail of incomes for two of them only.
- People who move, and rents or wages that change in one place only.
- What a carbon tax adds to the price of everything else, and households that burn less. Farmers who work for themselves are not counted
  among jobs, so rural departments lose more than shown.
- A department hides its own contrasts: Insee's study of 2026 finds much wider gaps between types of municipality.

The simulator page shows these results with their limits beside them (`python lancer.py ecran`).
