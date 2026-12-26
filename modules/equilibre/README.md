# equilibre

Which of the 38 branches grow and which shrink once prices have moved. `branches` keeps recipes fixed and gives the first bill. Here buyers
turn to what has become cheaper, work and machines go where they are better paid, and every market clears (computable general equilibrium).

```
python lancer.py equilibre                                    # five shocks side by side
python lancer.py equilibre carbone=100                        # a carbon tax; add recettes=travail to lower contributions with it
python lancer.py equilibre prix:BZ=50 droits:CL=10            # world prices, tariffs, by branch code
python lancer.py equilibre taxe:AZ=10 tva:IZ=5 productivite:CL=5 etranger:CL=-10
python lancer.py equilibre depense=1 investissement=-0.5      # public purchases, in points of GDP
python lancer.py equilibre scenario=scenarios/branches/taxe-carbone-100-euros.toml
python lancer.py equilibre reforme=reformes/investir-par-l-impot-des-aises.toml
python lancer.py equilibre sensibilites
python lancer.py equilibre choix
python lancer.py equilibre controles
```

- `modele.py`: reads the input-output table and emissions of `packs`, then looks for the prices, pay and output that clear every market.
- `lecture.py`: reads scenarios and reforms, compares with published results.

Each shock is read twice: right away, when machines stay put and few buyers turn elsewhere, and once everyone has moved.
The starting year is the first one frozen, 2019 for France: before the health and energy crises. `annee=2022` changes it.

## How far to trust it

The total of jobs is given. This model says where activity goes, never how much a downturn destroys: read `circuit` or `dsge` for that.
Whatever the State does not collect or spend goes to households, the trade balance stays as it was, and investment keeps its volume.

With the choices of each published study, 6 results of 12 are found within a quarter, and all 12 have the right sign. They come from
models of the same family: they check the machine, not that the economy behaves this way.

- Output and income of the branch that is taxed are found: farming under a tax on sales, refining under a fuel tax and a carbon tax.
- What work and machines earn in the whole country falls about twice as much as in the Banque de France's study.
- With the CAE's choices, emissions fall more than published, 9 % against 6 %, and refining less, 11 % against 29 %.

The Banque de France's study lets the rest of the world share the country's bad luck (`aversion` in `equilibre_publies.toml`).
A reform is read here with trade that must balance, which changes the answer: when prices rise here, foreigners pay part of the bill, so households may
buy more while GDP falls. How much foreigners pay is uncertain.

- Fuel use falls where the tax makes it dearer, whatever the machine at hand: no technology is described, and power plants cannot change fuel.
- Emissions are split between fuels by a rough rule, and the share that comes from cement, steel or waste is a choice: `[procede]`.
- Taxes and benefits of a reform move nothing here, since work offered does not change. Only what the State buys does.

The simulator page shows these results with their limits beside them (`python lancer.py ecran`).
