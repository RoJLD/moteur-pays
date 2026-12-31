# modules

Pieces that plug into the base: a macroeconomic model, taxes and benefits, public debt. One folder each.

`dette_publique/` projects the public debt. Short debt follows the short rate at once; longer debt keeps its old coupons
until it falls due, so a rate rise bites slowly. The primary balance is constant after the last targeted deficit; for
France, the same path with the cost of ageing (`vieillissement.py`, from `generations`) is printed beside it, 2 points of debt higher in 2035. An effort
costs activity through one multiplier, and that loss is permanent, which is the unfavourable case. `placements` is what a country borrows
beyond its deficit to hold assets; it is zero unless its calibration says otherwise. France's long rate is the Government's
assumption, 4.3 % from 2027; the debt at the latest rate seen on the market (`marche_des`, read in the extract at each
refresh) is told beside it and never replaces it: 143 % of GDP in 2035 instead of 141 at November 2026's 4.8 %. Not modelled:
what `plans/` adds below.

`plans/` reads a recovery plan under one school of thought. Each measure acts on GDP by its age, as a study measured it, and
that loss may fade, unlike the single multiplier above. It also adds what `dette_publique` leaves out by default: rates that
rise with the debt, ageing, indexed bonds, cash reserves (`emprunts_an`). With all of them off, it gives the same baseline.

`python lancer.py modeles` gives the engine the GDP path of Mésange or ThreeME and compares the public balance found.
Spending comes within 0.15 point of GDP of both. A VAT cut costs 0.3 point too much against Mésange, and lower employer
contributions 0.4, a carbon tax 0.3 against both: the engine misses what jobs and prices bring back to the budget, so it is too harsh on tax cuts, and too
kind to tax rises.

`plans/branches.py` then says what a plan does to emissions and to industry. Activity lost through what households, public
services or investors buy falls on the branches that supply them, with fixed recipes. A carbon tax follows instead the study
its school names, which includes the change of fuels. One point of GDP of it comes to 61 euros per tonne here, 62.5 in the
Treasury's paper. Climate damage avoided is not counted, and the revenue does not shrink with emissions beyond what lost
activity takes away.

`organisations/` says who can stop a decision in the UN, IMF, EU, NATO or WTO, and counts any vote there, with the counting of
`deliberation/`. `traites/` holds published series against what a treaty promises; its verdicts are not legal findings.

`branches/` tells who depends on whom among 38 branches: suppliers, customers, imports, and what a demand sets in motion. It is
Leontief's model: fixed recipes, no shortage, income not spent again.

```
python lancer.py branches [fr|de|it|us]          # every branch: weight, pull on the others, imports, exports
python lancer.py branches CL               # one branch
python lancer.py branches scenarios/branches/plan-construction.toml
python lancer.py branches importations     # what households, government, investment and exports contain
python lancer.py branches carbone          # emissions of each branch, and for whom
python lancer.py branches scenarios/branches/petrole-plus-10-euros.toml
python lancer.py branches scenarios/branches/taxe-carbone-100-euros.toml
python lancer.py branches controles us
```

Prices travel the same way: a dearer import or a carbon tax raises costs branch after branch, and every euro is traced to who
pays it. Quantities and wages do not react, so it is the bill before anyone adapts. Emissions abroad are not counted, and a tax
at the border assumes that imports are made as they are at home.

Its checks do not all pass. Foreign content matches Insee and the OECD within 2 points for domestic demand as a whole,
and Insee for French exports. It is 3 points above the OECD for French investment, and 4 to 6 points above it for exports. Why
is not established; the OECD works from its own world table. A barrel 10 EUR dearer gives 0.29 point of household spending,
against 0.31 to 0.36 at Banque de France. Emissions for domestic demand are 6 to 8 % above Insee's.
For Italy, foreign content is found for domestic demand, and is 4 points above the OECD for investment and 7 for exports. For Germany
nothing is within 2 points: 3 below for domestic demand, 5 above for exports.

## The circuit

`circuit/` makes activity a result instead of a figure typed in. Households, firms, banks, government and the rest of the world
pay each other; every payment has a payer and a receiver, so the five balances add up to zero. A measure moves income or costs,
then spending, jobs, wages, prices and foreign trade answer. France only: it is the only country read here that publishes both its
branches and its cash benefits.

```
python lancer.py circuit                              # seven measures, 1 point of GDP each
python lancer.py circuit cotisations_employeurs       # year by year, debt included, and who pays whom
python lancer.py circuit tva=-0.5 prestations=0.5     # several at once; a negative amount brings money in
python lancer.py circuit tva retour_au_travail=0.6    # another reaction for this run
python lancer.py circuit energie=petrole-plus-10-euros.toml   # dearer energy or a carbon tax, from scenarios/branches
python lancer.py circuit energie controles            # the same, against Mésange
python lancer.py circuit reactions                    # the 22 reactions, their ranges and sources
python lancer.py circuit controles
```

Firms hire when labour costs less and invest when sales rise or capital costs less. Sizes come from the country's accounts. Most
long-run reactions are read in Mésange 2017; eight others, mostly speeds, are fitted on two of its variants, and three of those end
up at the edge of their range. So agreement with these two variants (GDP and public balance over ten years) proves little. One of
their figures is just missed: public investment in the second year, 1.14 % of GDP against 1.44.

The three variants left out of the fit pass from the first year to the tenth. For a cut of the CSG, a tax on household income, the
first year is 0.53 % of GDP against 0.41 in Mésange, and for public spending 0.86 against 0.76. Until 2026-12-30 they were twice
too strong and 1.4 times: the speed of consumption was fitted, 0.81 of the way in a year, and is now read in Mésange's own
equation, 0.53. Public spending is spread as Mésange spreads it, 46 % of it cash benefits; public services alone act more, and no
published figure checks them here. A VAT cut gives 0.64 % of GDP in the tenth year against 0.78, and a public loss of 0.38 point
against 0.44. Jobs are not compared.

Employees bargain over what is left after tax, as in Mésange: a cut of household tax by 1 point of GDP takes 1.2 % off gross wages in
the end, `impot_salaires`, read there and not fitted. Without it, set to 0, prices rose for ever after a CSG cut. They are now 0.1 %
up after ten years against 0.4 in Mésange (1.6 before), and unemployment ends 0.67 point lower in both. In exchange they no longer
rise in the first five years, 0.0 % against 0.5: of 15 published prices, 12 come within 0.3 point and the three misses are there.
A tax on wealth or on pensions leaves wages alone, so the circuit reads it as a benefit: `Part.circuit` in `menages/effets.py`.

Wages follow consumer prices at first, then only the prices firms receive, VAT left out, as in the wage equations of Mésange:
`vitesse_indexation`. At 0, wages followed VAT for ever: a cut held labour costs down and paid for itself in ten years, which Mésange
does not find. The pull of unemployment on wages was also misread until 2026-12-30: 1.8 % per point, not 1.

After ten years the effect of a VAT cut fades here, to 0.32 % of GDP after twenty and 0.17 after thirty, while Mésange keeps 0.7. There,
VAT also weighs on what firms invest, and the cost of capital on prices. Tried here, that channel mends VAT but takes lower employer
contributions further from Mésange, so it is left out.

### Dearer energy

`circuit/energie.py` takes the first-round bill from `branches/prix.py`: who pays more for dearer oil or a carbon tax, use by use.
What goes abroad leaves the circuit, a tax reaches government, and sellers pass the cost on at the pace of VAT, `vitesse_tva`,
their profits bearing it until then. Spending, jobs, wages and trade then answer as they do to any measure. For 10 euros more a
barrel: prices 0.27 % up in the second year, GDP 0.17 % down in the fifth, debt 1.9 points of GDP up after ten.

These are low figures. No speed or reaction was changed for energy, and Mésange 2017 publishes both shocks
(`hypotheses/circuit_energie.toml`, written down before the first run). The signs agree everywhere. At the usual margin, 0.3 for 1
point of GDP, so 0.06 for this rise in oil, 6 of 10 GDP figures pass, 6 of 10 public balances and none of 10 consumer prices.
GDP falls by half to nine tenths of what Mésange finds, prices rise by about 60 % of it in the first years and much less in the tenth.
The known part of the gap: the branch table has foreign customers pay over a quarter of the oil bill and households under two thirds, while in
Mésange households' prices alone take up nearly all of it. Passing it all on in the first year mends little. So read them as a floor.

Nobody burns less because energy costs more, other countries do not react, and the quarters do not see energy. The simulator and
the reforms do not offer it yet. A carbon tax follows the VAT setting of its own scenario file, none for the one given here.

### Quarter by quarter

```
python lancer.py circuit trimestres prestations       # one or several measures, quarter by quarter
python lancer.py circuit trimestres controles
python lancer.py circuit trimestres caler             # fit the quarterly speeds again
```

`circuit/trimestre.py` says when a reform acts. It keeps the equations and the long run of the annual circuit, and takes its speeds
from the tables Mésange 2017 gives for each of its quarterly equations, one by one: `hypotheses/circuit_trimestre.toml`. Only the
speed of VAT is a choice. `reforme` and the simulator show the first years, and what speeds a third slower or faster would give.

It never saw what the whole of Mésange finds, so that comparison is a test: 21 GDP figures of 23 and all 23 public balances come
within 0.3 point; the annual circuit, fitted on ten of each 23, gets 22 and 23. A euro of public purchases and works brings 1.01
euro of GDP in the first quarter and 1.32 over twenty. In French data from 1980 to 2010, Cléaud, Lemoine and Pionnier (Insee, 2013)
find 1.1, then 0.5, with a 68 % interval of about -0.4 to 1.5: how long the effect lasts is not known.

It starts a little more slowly than the annual circuit: their yearly averages differ by up to 0.23 point of GDP for 1 point of
measure. Averaging the quarters instead of keeping an annual circuit was tried: GDP is then no closer, and prices drift further from
Mésange after five years, 2.8 % against 1.8 ten years after public works. So the quarters are shown for the first five years only.
The date when an effect changes sign is fragile: for `reformes/tva-contre-prime.toml`, activity falls below its path in 2035 for
one and at the end of 2032 for the other, by less than 0.01 % at first, and each correction of the circuit moved that date by years.
Each step is taken on 1 January, and money counts once it is paid: the time to
vote, prepare and hire is left out. Debt stays yearly.

Prices follow wages, not the passing gain in output per head that a boom brings, as in Mésange, where they follow wages corrected
by the trend of productivity: `productivite_prix` in `hypotheses/circuit.toml`, 0 today, 1 for the old behaviour. With 1, prices
fell when demand rose, exports held up, and the effect of public spending faded too late.

### Debt, rates, activity

`circuit/boucle.py` closes a loop around the circuit: a reform that is not paid for adds to debt, lenders ask for more, the higher
rate holds activity back, and lost activity adds to debt. Both figures were already in the repository, read in studies and not
fitted here: 0.03 point of rate for each point of GDP of debt, from 0 to 0.06 (`hypotheses/revue.toml`), and up to 0.19 % of GDP
lost for each point on the long rate, from 0 to 0.5 (`hypotheses/monde.toml`, Banque de France).

It is small over ten years. A corporate tax cut of 1 point of GDP adds 10.5 points of debt, 0.28 point of rate and takes away
0.04 % of GDP; at the high end of both studies, 0.62 point and 0.26 %, which wipes out what the cut brought. The rate answers
debt slowly and evenly: a sudden loss of confidence, as in Italy or Greece in 2011, is not in it.

The drag is the answer of a whole model, demand included, so it is added to GDP and never sent back through the circuit. Jobs,
prices and the balance before interest therefore leave it out, and so do the quarters. The controls above compare the circuit
alone with Mésange, so this loop neither helps nor harms them: no published figure checks the loop as a whole.

Left out: central bank, effect of wealth on spending, skills, public jobs apart from private
ones, and what public investment adds to productivity.

## Who gains, who loses

`menages/` splits France's households into forty groups, five levels of income by eight family situations. How many there are in
each is published; their wages, taxes and benefits are estimated so that every published total is found again, by income and by
family. Only the OECD's public tables are used, no survey file.

`python lancer.py menages tva=-0.5 prestations:modestes=0.5` gives the gain or loss of each group on day one, then after five
years once the circuit has moved wages, prices and jobs. A group's gain is an average: inside it some gain and others lose, and
nothing here says how many. New jobs are shared like today's wages, so the unemployed who find one are not seen. Wages and
benefits follow prices fully after five years, VAT included, which is favourable to households.

Against Insee's survey, shares of income and of direct taxes come within 2 points for each fifth, but one: the top fifth pays
59 % of direct taxes here and 63 % at Insee. VAT by product is our reading of the legal rates.

`reformes/` reads one file per reform, in the format of `plans/`, and gives all of it at once: see `reformes/README.md`. The
circuit gives every household the same reaction, so taxing the rich slows spending too much, and helping the poor lifts it too
little.

## Assistants

`assistants/` lets an AI answer from the public data and the engine, draft a text, propose the answers to a form, or prepare the
examination of a request. It never decides: each function gives back something for a person to read, and nothing is filed or sent.

Who runs the model settles what it may read, in `regles/assistants/`. Claude, a service outside, reads public data only, and the code
refuses a rule file that says otherwise. Private data of the State, the group's debates and personal data are for a model that Ollama
runs on a machine named in the rules. The cloud models that Ollama also offers are refused, and so are proxies and redirections. Set
`OLLAMA_NO_CLOUD=1` on that machine all the same. If a listed address leads elsewhere, through a tunnel for instance, the code cannot tell.

```
python lancer.py assistant chercher pension de réversion       # search, without any AI
python lancer.py assistant local=qwen3:8b "Combien coûte ...?"  # a model of this machine
python lancer.py assistant "Combien coûte ...?"                 # Claude: `pip install anthropic`, an account, and each question is billed
```

```python
assistant = Assistant(lire_regles_assistants(chemin), Local("qwen3:8b"))
assistant.repondre(question, sources)  # sources: Source(code, nature, contenu), only what the person who asks may already see
assistant.rediger(demande)  # a draft that `lire_texte` accepts, and its reasons
assistant.remplir(demarche, recit)  # values, each with the words of the person it comes from
assistant.preparer(regle, dossier)  # points to check and questions to ask, without a decision
```

A refusal is an `Irregularite`. What a machine can check is checked: a quote must be, word for word, in what the model read; a figure
found in nothing it read is listed; a form field must accept its value. A real quote can still be misread. Small models often misquote:
their values are then left out. A question typed by hand may name someone: only e-mail addresses, phone, social security and account
numbers stop it on its way outside. An answer takes from seconds to minutes, so an app must not hold a lock meanwhile.

## Dated rules

`regles/` applies taxes and benefits written as TOML, each version dated and tied to its article. France's
own, as of September 2026, are in `packs/fr/regles/`; `tests/regles/` holds an imaginary country that shows the whole format.

```
python lancer.py cas-types                                     # fifteen French households: net wage, taxes, benefits
python lancer.py cas-types reformes/regles/prime-doublee.toml  # who gains or loses under other rules
python lancer.py cas-types couple_un_smic                      # one household, every step down to the article
python lancer.py cas-types salaire parent_smic                 # what is kept of a pay rise, as the wage goes up
```

```toml
[parametres.plafond_aide]            # a figure; [baremes.x] is a scale, with tranches = [[threshold, rate], ...]
nom = "Plafond de l'aide au logement"
[[parametres.plafond_aide.versions]]
debut = 2026-01-01                   # runs until the next version, or until `fin`, excluded
valeur = 1500
source = "Code fictif, art. 5"       # `lien` can hold its address

[regles.aide]
nom = "Aide au logement"
entite = "foyer"
[[regles.aide.versions]]
debut = 2022-07-01
formule = "min(loyer * 0.2, plafond_aide) if revenu < 40000 else 0"
source = "Code fictif, art. 5"
```

- A formula reads the data, rules and figures of its own entity, `foyer.revenu` from the group a person belongs to, and
  `somme(salaire)`, `compte(enfant)` or `nombre()` over a group's members. Also: `bareme(impot, x)`, `min`, `max`, `abs`,
  `arrondi(x, pas)`, `tronque(x, pas)`, `puissance(x, n)`, `and`, `or`, `not`. Anything else is refused.
- A reform is a file read after the country's: it wins while it is in force, even over a later version already voted.
- A rule not in force that day gives 0. A figure or a scale not in force that day is an error.
- `python lancer.py regles tests/regles/cas.toml` explains each result down to the data, then compares with the reform.

`evaluation/` freezes what a reform promised, with a digest that can be annexed to the published act, then gives a verdict once
the date has come: kept, partly kept, not kept, went the other way, or cannot tell. A level reached is not an effect: the
effect needs a study, or a comparison with other countries (`comparer`). It also recomputes the marks the French State gives
to its own targets (`performance`). Promises are in `packs/<country>/evaluations/`, each figure with its address.

`transparence/` keeps declared interests, meetings and lobbying in one register, then checks them against each other: late or
missing declarations, a meeting only one side published, a decision taken despite an interest. `texte=` prints who
was met before a text. `exemple.toml` is invented, people and firms included.

`achats/` follows a purchase from the need to the last payment, and a grant from the accepted request to what must be given back.
The amount and the day give the procedure; offers stay closed until the last day; whoever has an interest in a bidder (from
`transparence/`) cannot choose; nothing is signed without credits in `comptabilite/`. `controles.py` looks across purchases: needs cut
into pieces, the same supplier again and again, late payments. `python lancer.py achats travaux 120000` names the procedure.
Not done: framework agreements, negotiation, subcontractors, price revision, paying the advance, the guarantee held back.

`regalien/` covers budgets and organisation only, nothing operational. `domaines.toml` ties each mission to the functions of the
national accounts, `packs/<country>/regalien/` to a country's programmes and ministries. `cible defense 3.5 2035` prices a target.

`etat/` covers what a State needs to run, for a country whose pack has an `etat/` folder. `python lancer.py etat` shows posts and
their average cost by ministry, buildings and their condition, and how the big IT projects moved from one edition to the next.
`etat recruter 1000 9` says what hires in September cost this year and the next; `etat bureaux 25000 1000 cout=300` what space
could be given up; `etat avis projet 12` whether a purchase must first be shown. Office tools are only listed, to be taken as they are.
Limits: the building inventory dates from 2021 and most conditions are blank; ceilings are those proposed, not voted; the average
cost includes pension contributions, so one more hire costs less at first; a cost that rises may come from a wider project.
Payslips are in `agents/`, purchases in `achats/`; nothing here manages one agent or one building.

`deliberation/` turns a proposal into a decision that can be checked: `textes` (compare, amend, keep arguments on their
passage), `votes`, `assemblees` (notice, quorum, minutes), `actes` (a register whose past cannot change unnoticed) and `fabrique`
(does the coded rule say what the adopted text says?). `demarches/` follows a request from its form to the appeal. Both read the
law of each body in `regles/`; `reglement.py` holds what they share. `droits/` says who may do what, through dated roles,
delegations, and organisations that people act for. `participation/` holds petitions, consultations and participatory budgets.
`documents/` holds retention schedules and the search. `vie_privee/` says how long what concerns people is kept. `app/` puts
accounts and screens on all of them.

## Registers and requests

`registres/` keeps people, organisations, addresses and goods, or whatever `regles/registres/` declares, and the dated links
between them. `python -m modules.registres.exemple` runs an invented one.

- Nothing is overwritten. Each value has the day it became true and the day it was learned, so a late or corrected fact does not
  hide what was believed before.
- About people, each field must say why it is kept, and the register for how long. `a_effacer` lists what is due; someone erases.
- An erased record leaves the journal whole: it holds sealed fingerprints and random codes, never the information. Copies and
  backups are not reached.
- Not here: who may read what, and the log of readings (both in `app/`), encryption of the file, merging two records of the same person.
  It is meant for a few thousand records.

`echanges/` lets institutions ask each other for what a person already told one of them: `python -m modules.echanges.exemple`.

- `regles/echanges/` lists every reading allowed: who, which fields, what for, by which law. The rest is refused. The list can be
  published.
- An agent reads for an open request only, and the person is found by what they wrote in it. There is no central file and no
  common number. A yes or no can replace a date of birth.
- Each reading, refused ones too, leaves the same line on both sides. The person sees who read what and why, and can have it looked
  into by someone else than its author. The log never holds what was read.
- Not here: checking who is asking (password). `app/` keeps its own log of readings inside a group.
- `federation/` does the same between separate machines, with signed messages and a list of members that nobody owns: see its README.

`demarches/droit.py` answers "what am I entitled to?" with the dated rules of the country, on the day of the request.

```
python lancer.py droit                                                # the requests it can calculate
python lancer.py droit tests/demarches/prime-parent-seul.toml detail  # one request, every step down to the article
```

It also lists what it assumed and what only a person can check. It never decides: a person does, and one who departs from the
calculation must say why. France has five so far: prime d'activité, RSA, housing aid, unemployment benefit and the basic pension.
They take one month's income as unchanged, so the amount is an order of magnitude.

`versements/` follows a granted request to the payment, as `regles/versements/` says: `python -m modules.versements.exemple`.

- Each month is paid once, on its day, then waits for a new declaration when the last one is too old.
- News learned late corrects the months already paid. The difference is paid on top, or becomes an overpayment.
- An overpayment can be contested, waived, given back, or held back month by month. The answer and the waiver carry a name and a
  reason. When the law gives no scale that the form can feed, nothing is held back until an amount is agreed.
- `creance.py` is the other way round: a fee or a fine owed to an institution, paid, contested or waived.
- `flux.py` adds up what really moved as ledger entries, by year, payer and budget programme.
- Not here: the bank transfer, fraud and its penalties, half months, yearly increases of a pension, and the comparison with the
  budget voted, which needs every beneficiary. A correction owed is paid even when an older overpayment remains.

## Trades

Each trade reuses the forms, registers, rules, payments and claims above, and ends in the ledger. The figures are in
`packs/fr/metiers/` and `regles/`; no lawyer has read them.

- `entreprises/`: opening a business, inspections, mergers, trademarks, statistics. See its README.
- `agriculture/`: area payments of the common agricultural policy, from the request to the balance, with late requests and checks.
  `python -m modules.agriculture.exemple`. Not here: aid by head of cattle, mountain areas, penalties for a false statement.
- `energie/`: the energy voucher, a regulated bill and its taxes, what a supplier may do when it is not paid.
  `python -m modules.energie.exemple`. Not here: gas, off-peak prices, how the regulator sets the grid charge.
- `vie_civile/`: what to do and by when for a birth, a move or a death (with `demarches/guichet.py`), the price and life of
  identity papers, an election by lists: roll, proxies, secret ballot, seats. `python -m modules.vie_civile.exemple`. Not here:
  marriage, nationality, voting online, elections other than municipal ones.
- `ecole/`: school grants from the request to the last instalment, the result of an exam, places given out from ordered wishes
  and published points. `python -m modules.ecole.exemple`. Not here: boarding and merit bonuses, meals taken off the grant,
  university.
- `sante/`: what public insurance gives back, sick pay from the request to each payment, a health record whose readings the
  patient decides and sees. `python -m modules.sante.exemple`. Not here: private insurance, hospital daily fee, work accidents,
  the official list of who may read which document. No real health data belongs in this repository.

## Land and building

`urbanisme/` goes from a plot to the tax on what is built there: `python -m modules.urbanisme.exemple`, or
`python lancer.py urbanisme tests/urbanisme/maison.toml detail` for one project.

- `cadastre`: plots through time, who holds them and in what shares. A division must cover exactly the plot it replaces.
- `plan`: zones, their limits, and restrictions laid over them. Each rule is respected, broken, or left to check when the project
  does not say; built share and distances are measured on the drawings.
- `autorisation`: which permission to ask and how long the answer takes, by the country's dated rules; then the request, through
  `demarches/`, and the tax, as ledger entries.
- The plan and the cadastre are invented examples; the thresholds and the tax are France's. A country is a file like
  `regles/urbanisme/fr.toml`.
- Not here: real maps, curved borders, relief, the look of a building, demolition, housing estates, and what councils exempt.
  Prefer metres in a projected system: degrees would give wrong areas.

## Water, waste and transport

`services_publics/` follows a service from the reading of a meter to its accounts.

- `python lancer.py services` reads the real 2025 accounts of the services of Angers Loire Métropole: what users, taxes and grants
  pay, what running the service leaves, and the price rise a given spending would need.
- `python lancer.py services facture tests/services/eau.toml` computes one bill down to the vote behind each price. The water bill
  the council publishes for 120 m³ is found to the cent, before and after the rise of April 2026.
- `abonnement` keeps readings, bills cut wherever a price changes, leaks (what exceeds twice the usual use is given back once a
  repair is proved), payments and reminders. `flux` turns bills into ledger entries, none of which names a user.
- A service is a file of `regles/services/`; one that charges by the bin is given as an invented example.
- Not here: direct debit, a scale by blocks of use when the price changes mid-bill, and the link between a bill and a published
  account, which also holds sales to other towns.

## Budget and books

`comptabilite/` keeps the budget and the books of a small institution, from the vote to the closing, and turns them into flows of
the shared ledger: see its README.

`institution/` ties registers, books and meetings together for any institution with members: journal, offices, general meetings, accounts
to approve. Its `pieces/` add how money comes in, where a surplus goes and when a vote takes effect, and `fabrique.py` makes an
institution from a file that names
the pieces it wants: see its README.

`association/` is made of fees, gifts and a result carried over, `cooperative/` of shares, sales and a surplus shared out, plus its review.
See their READMEs.

`agents/` holds the staff of an association or a municipality, their pay, what the body owns, and its letters: see its README.

`commune/` runs a municipality: council, budget, staff, civil registers and everyday services, tied together: see its README.

`continuite/` keeps a municipality working when its machines no longer answer: see its README.

## Taxes and customs

`fiscalite/` holds the tax account of a person or a firm, from the return to the appeal, the customs duties of an import, and the choice
of what to check: see its README.

## Several countries at once

`monde/` is the world layer: it holds what belongs to no country, and links copies of the same country engine. Each country
gets what its partners buy from it and returns what it buys abroad, both as a share away from its own path; the layer starts
again until no figure moves. Whoever is not modelled is the rest of the world, which buys and sells what is left of each
total and does not react.

```
python lancer.py monde                                                 # a German stimulus; France and Italy linked
python lancer.py monde controles                                       # the six checks
python lancer.py monde scenarios/monde/six-pays.toml                   # the same with the six countries
python lancer.py monde scenarios/monde/relance-americaine.toml         # an American stimulus
python lancer.py monde scenarios/monde/relance-allemande-zone-euro.toml  # with the euro area's shared interest rate
```

The country linked here is the smallest one: today's debt projection, plus imports that follow GDP. What it sells abroad
lifts its activity through the same multiplier as public spending. Links go through shares of exports, so no exchange rate is
needed, and a country with another currency joins by its name in the scenario file. With links off, each country gives the
figures it gives alone. Countries are linked over the years they share: Japan is projected from 2025, the others from 2026,
so Japan runs its first year alone.

How much a country imports when its demand rises is read in Bussière and others (2013), country by country: 1.4 for Germany
to 1.9 for Italy, and the G7's 1.65 for South Korea, which the study leaves out. They are estimated on quarters and applied
here to years. The low case is 1, the long-run value; the high case is the same study's reaction to GDP.

A scenario can turn on a second channel, `canaux = ["commerce", "taux"]`, and name unions of `packs/monde/unions.toml`.
Members of a union then share one interest rate, which rises by 0.5 point per % of the union's activity, after Taylor (1993).
Members without a pack count in the union's GDP and are assumed not to move: France, Germany and Italy are 63 % of the euro
area. The rate only changes what new borrowing costs.

| Scenario, 1 point of GDP of public spending for two years | Result with the middle multiplier |
|---|---|
| Germany, three countries linked | French GDP +0.037 %, Italian +0.034 %; 0.003 to 0.17 % for France across multipliers and import reactions |
| Germany, six countries linked | French GDP +0.037 %: three more countries change nothing visible |
| United States, six countries | South Korea +0.11 %, Germany +0.07 %, Italy +0.06 %, Japan +0.06 %, France +0.05 % |
| Germany, with the shared rate | the rate rises by 0.14 point; French debt in 2035 is 0.20 point of GDP higher, against 0.04 lower by trade alone |

A union can also borrow in its own name: `[emprunt.<union>.montant_an]`, in points of the union's GDP. Each member receives
its share of that GDP to spend, which lifts its activity and leaves its own balance alone, then pays its share of the
interest. The union pays the average of what its known members pay on new borrowing, weighted by their GDP, and repays
nothing over the years run. Each member's part of the common debt is shown beside its own. Members without a pack receive
their share too and are assumed not to move, so what they would buy from the others is missing.

For a scenario that names a union with budget rules, each member's own path is read against the reference values: the years
with a deficit above 3 % of GDP, and the average fall of the debt against the one asked (1 point a year above 90 % of GDP,
half a point between 60 and 90 %). Common debt is not in a member's own debt. Only the reference values are read: the
spending path agreed with each country and the balance corrected for the cycle are not computed.

```
python lancer.py monde scenarios/monde/relances-nationales.toml  # France, Germany and Italy each borrow to spend
python lancer.py monde scenarios/monde/emprunt-commun.toml       # the same spending, paid by a common loan
```

| Scenario, 1 point of GDP for two years in France, Germany and Italy | Debt in 2035, against the path without spending |
|---|---|
| Each borrows alone | France +1.10 point of GDP, Germany +1.12, Italy +1.24. Written before the run: more than 2 points for Italy. Italy does pay most, but the guess was too high |
| The union borrows | own debt 0.5 point lower than without spending, plus 1.6 to 1.7 point of common debt; against borrowing alone, Italy −0.10, France −0.09, Germany +0.05. Written before the run: Italy gains, Germany loses, under 0.2 point each. It held |

In both cases France and Germany stay above 3 % of deficit in each of the ten years, with or without the spending, and their
debt rises; Italy's falls, by less than the point a year asked.

Every run also shows who holds whose public debt, from the IMF's survey of portfolio investment at the end of 2023: the
share of each country's debt in the hands of each partner's residents, what that is worth against the holder's GDP, and the
interest that moves between countries with the scenario. German residents hold 3.2 % of France's public debt and Italian
residents 2.4 %; French residents hold 2.7 % of Italy's, which is 2.8 % of French GDP. Japan and South Korea do not tell the
IMF who issued what their residents hold: they have no line, and nothing is put in its place. This is a reading of the
results, not a link: holders keep their share, are paid the debt's average rate, and no one sells. A rise of one country's
rate because another's debt worries lenders is not modelled: no sourced figure for it has been read yet.

```
python lancer.py monde scenarios/monde/qui-detient-la-dette.toml  # three stimuli, a shared rate: who gets the interest
```

With the three stimuli and the shared rate, the extra interest one of the three pays the residents of another in 2035 is
at most 0.003 % of the receiver's GDP, under the 0.02 % written before the run. France pays Germany's residents more than
it receives, as written. Written too: France receives more from Italy than it pays. It did not hold, narrowly: 72 against
79 million dollars.

The ECB's EAGLE model finds under 0.1 % for the rest of the euro area after such a German stimulus when interest rates
react, and 0.25 % at most when they are held. That estimate is for the rest of the euro area, not France, and its model has
prices: the comparison gives an order of magnitude and no more.

### A currency that moves

```
python lancer.py monde scenarios/monde/euro-plus-10.toml  # the euro is worth 10 % more against every other currency
```

A third channel, `canaux = ["commerce", "changes"]`, lets a scenario say what a currency is worth each year, in % away
from its path, against the currencies that do not move (`[change.EUR]`). Nothing says why it moves. Two things follow.

- **Trade.** When the buyer's currency gains 1 % on the seller's, the buyer buys 0.18 % more from that seller. Each flow
  is moved once, from the buyer's side, so every sale keeps its buyer and the world still closes. Trade inside one
  currency does not move. The figure is our product of two of Leigh and others (IMF, 2017): the share of an
  exchange-rate move that reaches prices, times how volumes answer prices; an average of 60 economies, none of it
  France's own. What prices make a country buy abroad instead of at home is demand lost, through the same multiplier.
- **Prices.** Consumer prices fall 0.04 % per % the currency gains on its partners', after the ECB's Economic Bulletin
  (3/2020), an estimate for the euro area that is "not always significantly different from zero". The country's
  projection takes it as inflation the year it moves.

The trade table names six countries, and 73 % of what France sells goes to the rest of the world. So
`packs/monde/extraits/commerce_zones.csv` freezes each country's trade with the euro area as a whole: a third of what
France sells to the rest of the world is sold in euros, and does not move. The OECD's table has the 21 members of 2026
for every year.

For France, the hypothesis was written before the channel's code. **Five parts of six held.**

- French exports of 2027 are 0.8 to 1.2 % under their path: **no, 1.27 %.** Prices take 1.08 % off; the rest is what
  Germany and Italy, hit too, no longer buy.
- French GDP is 0.3 to 0.8 % lower: 0.72 %.
- French debt of 2035 is 2 to 5 points of GDP higher: 4.81, of which 1.7 from the first year, when GDP in euros is
  1.1 % smaller. Trade makes nearly all of it; prices alone would add 0.11 point.
- Germany loses more activity than France, Italy less than Germany: 0.91 %, 0.72 %, 0.68 %.
- The United States gain under 0.1 % of activity: 0.07 %.
- US, Japanese and Korean public debt held by French residents loses under 0.5 % of French GDP in value: 0.48 %.

With the low and high ends of both figures, French debt of 2035 is 3.8 to 5.6 points higher. The same IMF study finds
1.5 % of GDP of net exports for a 10 % move on average, on all of a country's trade; here France's net exports lose
0.74 % of GDP, on the 60 % of its trade that changes currency.

What holders gain or lose is a reading (`Creances.reevaluation`), as if each debt were all in its issuer's currency: it
changes neither what holders spend nor any rate.

Export prices in the seller's money, the terms of trade and energy priced in dollars are not there. Everything happens
the year the currency moves, when the study finds most, not all, of the effect within a year.

### Rates that move a currency and reach the others

```
python lancer.py monde scenarios/monde/taux-americains-plus-1.toml  # American rates rise by one point
```

A scenario can raise a country's rates on new borrowing (`[choc.us.taux_an]`, in points), and two more channels carry
the rise abroad.

- `taux_change`: the country's currency gains 3.6 % per point its rates rise above the others', after a note of the
  Federal Reserve (Curcuru, 2017) that measures it for the dollar against the euro around the Fed's announcements. It
  is held here for as long as the gap in rates lasts, which the note does not say. The currency then acts on trade and
  prices as above.
- `contagion`: 0.40 point of the rise is asked of the other countries on their **long** borrowing, the assumption of a
  Banque de France note (Siena and Szczerbowicz, 2018) for the American term premium and the euro area. Only the
  United States are such a source (`sources` in `hypotheses/monde.toml`): no figure was read for any other country.
  Japan and South Korea take the euro area's figure for want of their own.

A member of a currency union cannot have such a shock: it has no rate of its own.

For France, written before the code of the two links. **Every part held.**

- French debt of 2035 is 1 to 2.5 points of GDP higher, and the long rates make more than nine tenths of it: 1.66
  points. The long rates alone would add 1.84; the dearer dollar takes 0.19 back.
- The dearer dollar lifts French exports by less than 0.1 % and French GDP by less than 0.05 %: 0.04 % and 0.03 %.
- American debt of 2035 is 6 to 12 points higher: 9.81, counting what its government lends since December 2026.
- French debt rises more than Italian debt, German debt least of the three: 1.66, 1.64 and 1.13, so the first by a
  hair.
- South Korea gains most activity from the dearer dollar: 0.06 %.

With the low and high ends of the figures, French debt of 2035 moves by -0.1 to +2.5 points: the low end is no
contagion at all, and then only the dollar acts.

### Rates that brake activity

```
python lancer.py monde scenarios/monde/taux-americains-plus-1-avec-frein.toml  # the same rise, with the brake
```

With `frein` among the channels, a rate that rises takes off the country's GDP what the Banque de France's model of
France finds (Aldama and Ouvrard, 2020): a point of the long rate costs 0.04 % of GDP the first year, 0.10, 0.16, then
0.19 % the fourth; a point of the short rate 0.02, 0.09, 0.14, then 0.17 %. A rise of both is the sum. The model stops
at four years: the fourth year's loss is held afterwards, which the source does not say. It is France's figure,
applied to every country. The loss is the model's whole effect and goes through no multiplier; the imports it removes
are sales the partners lose, so the brake of one country reaches the others through trade. It works on any rate the
country sees: its own shock, a union's shared rate, what its long rate catches from another country.

The same American rise, written before the brake's code. **Five parts of seven held.**

- French GDP of 2027 stays above its path, the dearer dollar outweighing the brake: +0.007 %.
- It is under its path from 2029 at the latest: from 2028.
- In 2035 it is 0.03 to 0.10 % lower: 0.075 %.
- French debt of 2035 is 1.8 to 2.2 points of GDP higher, 0.15 to 0.55 more than without the brake: **no, 2.24 and
  0.59.** The brake does not only take 0.075 % off: it also cancels the 0.03 % the dollar gave.
- American GDP of 2035 is 0.35 to 0.50 % lower: **no, 0.51 %.** The dearer dollar's own 0.14 % was left out of the
  written range.
- American debt is 10.3 to 11.5 points higher: 11.43.
- In what France loses in 2035, its own long rates count more than its partners' lower purchases: 0.076 % against
  about 0.03 %, the dollar giving 0.03 % back.

With the high end of every figure, Mésange's stronger brake among them, French GDP of 2035 is 0.39 % lower and French
debt 5.0 points higher.

**What is still missing of "prices, exchange rates and capital".** Only a rise written in the scenario moves a
currency: a union's shared rate, trade balances and flows of capital do not. No one sells a debt that worries them.
The brake is one country's profile lent to all, and it stops moving after four years.

Left out: what holders of a debt do when it worries them, what a higher rate does to activity, and any reaction
of the rest of the world. Trade shares are those of one year and do not move. The shared rate ignores inflation, so it is a
first sketch of a central bank, not the ECB's behaviour.

`aide_commerce/` describes the development aid of six donors, and carries a ban, a tariff or a trade agreement with chosen partners into
the branches of a country. It uses trade in goods by partner and product, not the matrix of `monde/`: see its README.

## What no country owns

`biens_communs/` reads a reserve that everyone's use runs down: today the carbon budget. France alone cutting its CO2 by
5 % a year moves the date the 2 °C budget runs out by 18 days, the six countries of the world layer by 2 years, and
everyone keeps it until 2100. See `biens_communs/README.md`.

```
python lancer.py biens_communs
```

## Communes together

`collectivites/` ties several municipalities of `commune/`: the grouping they form, what they hand over to it and the money
that follows, and the prefecture that reads the acts of all. See `collectivites/README.md`.

```
python lancer.py collectivites
```

## Grants shared among many

`dotations/` reads what the State hands each French commune, and says who gains and who loses when an envelope moves. First
run: 500 million euros moved to the equalising grants take from the largest cities and the smallest villages. See
`dotations/README.md`.

```
python lancer.py dotations
```

## Between two levels

`etages/` holds what sits between members and what is above them: the addition of their accounts, the money handed down
and the rule that binds them. First run: the fourteen regions under the State. A cut of 10 % of the State's grants costs a
mainland region under 1 % of its current receipts; the share of VAT is the lever that counts. See `etages/README.md`.
Levels can hang from one another, so that a change at the top comes down from level to level: `etages/chaine.py`, first
run from the federal government of the United States through the states to school districts and counties.

```
python lancer.py etages
```
