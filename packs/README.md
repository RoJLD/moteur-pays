# packs

One folder per country. `commun.py` freezes and reads extracts for any source. `ocde.py` turns the OECD's tables into the
accounting base, for any member country. `fmi.py` does it with the IMF's public finance statistics, for the countries outside
the OECD. `bce.py` does the same with the ECB,
which has more detail for the euro area: France, Germany and Italy read it, and take only the outlook from the OECD.

France's quarterly debt, balance and interest are the exception: `fr/insee.py` reads them at Insee, weeks before the ECB has them.

## The pack format

`pack.toml` names the country and lists its files: institutions, and one table per publication of flows. `format.py` gives
every field and reads a pack with `lire_pack(folder, *reforms)`. Only the name and the currency are required, so a pack can
start small. An institution such as a city can be a pack of its own: with `parent = "fr"` it keeps France's vocabulary and
institutions, and adds its own.

`flux_publics.py` adds what each level of government receives and pays, for any OECD country, in `<code>/flux/`; `flux_fmi.py` does the same from the IMF.

A budget has its own words. `[programmes]` in `pack.toml` names the country's list of missions and programmes, and the
table that ties each programme to a function of government (COFOG); an entry then carries its `programme`, and
`Pack.par_fonction(entries)` adds them up by function. `rapprochement.toml` sets a level's budgets beside its national
accounts, with the reasons for the gap; `rapprochement.py` computes the gap.

## France's budgets

| Files | Hold | Source |
|---|---|---|
| `fr/budget/` | the State by programme: spent 2024, voted 2025, proposed 2026; by ministry and revenue, proposed 2025; what each operator receives, 2026 and 2027; grants to associations, 2020 | data.economie.gouv.fr |
| `fr/argent_public/` | every tax and who receives it, spending by function and level, 2015 on; earmarked taxes by receiver, 2024 | OECD, data.economie.gouv.fr |
| `fr/un_service/` | who funds each commune, grouping, hospital and State operator, and what it spends on; ministries, departments, regions and social security branches are read from the folders above | data.economie.gouv.fr, geo.api.gouv.fr, Anap, Drees |
| `fr/local/` | municipalities, departments, regions and groupings, spent 2025 | data.economie.gouv.fr |
| `fr/services/` | services run in books of their own (water, waste, transport), spent 2025 | data.economie.gouv.fr |
| `fr/social/` | social security by branch, spent 2025 and proposed 2026 | the two social security bills |
| `fr/communes/angers/` | one city, spent 2025 | data.economie.gouv.fr |
| `fr/finance/` | what banks, insurers, funds and government own and owe at the end of each year, 2014 to 2025, and what government bought and borrowed | Banque de France at the ECB, OECD |
| `fr/exterieur/` | what France sells, buys, earns, pays, lends and borrows abroad, 2015 to 2025 | Banque de France at the ECB, OECD, IMF |
| `cartes/` | what keeps the map of flows up to date: the task that reads each source again (`sources.toml`), later editions found, what moved at the last readings | written by `packs/cartes.py` and `packs/rafraichir.py` |
| `fr/annuaire/` | directorates and independent authorities | api-lannuaire.service-public.fr |

What to know before using them:

- **State, by programme.** The source leaves out debt interest, tax refunds and the pension contributions paid by each
  programme. Only the 2025 bill by ministry has them. Special accounts are in neither.
- **Programme to function.** `fr/budget/fonctions.toml` is our own reading, one function per programme. It is not official.
- **Local authorities.** Main budgets only. Water, transport or waste often sit in annex budgets.
- **Social security.** The figures were copied from the bills' tables by hand, then checked by their totals.
- **Public contracts are left out.** Awards give a ceiling over several years, often repeated by each buyer in a group. They
  add up to 415 bn EUR for 2025, one buyer alone to 101, so they are not payments.

## Keeping the data up to date

`python -m packs.rafraichir` asks every source again, copies the new outlook of the OECD and the IMF into
`calibrage.toml` and `publies.toml` (`calibrage.py`), and writes in `sorties/rafraichissement.md` what changed: the data,
the projected debts, the checks. An extract whose figures did not move keeps its file and its date. Tolerances never move.

`.github/workflows/donnees.yml` does it on the 1st and the 15th of each month and opens a pull request when a figure
moved. Three things to know:

- It needs "Allow GitHub Actions to create and approve pull requests", in Settings, Actions, General. Without it, the
  branch is pushed and the run fails with the link to open the pull request by hand.
- A test that fails on such a pull request often means that a known mismatch moved. Explain it before changing the test.
- GitHub stops scheduled runs after 60 days without activity in a public repository.

What stays by hand: France's projection assumptions, read at the Senate and the Government; every figure retyped from a
page; the population and deaths of `fr/generations/`; the year a projection starts from, which the report points out when
newer accounts are published; the years frozen in the queries (budgets, local accounts, branches, US maturities).

## Adding a euro area country

`pack.py` names the country, its government subsectors and its two producers; the queries are in `bce_series.toml`. Then
`calibrage.toml` and `publies.toml`, as below. `it/` is the shortest example.

## Adding another OECD country

0. `pack.toml`, and the country's OECD code in `flux_publics.py`.

1. `pack.py`: name, currency, OECD code, subsectors, and what its accounts do differently.
2. `extraire.py`: the list of tables, plus any national source.
3. `calibrage.toml` and `publies.toml`: starting assumptions, and figures read elsewhere to check against.

`kr/` is the shortest example. Nothing else had to be copied from France, so there is no generator.

## Adding a country outside the OECD

`br/`, Brazil, is the first. It needs its two IMF codes in `extraire.py`, its currency and levels of government in `pack.py`,
a line in `flux_fmi.py`, then `saisis.toml`, `calibrage.toml` and `publies.toml`. What the format had to accept:

- **No accounts of households, companies and banks.** They stay empty, the checks say "not published", and the screen hides
  those sections. The debt model does not need them; the money circuit of `modules/circuit/` does.
- **Two publications for one country.** The IMF's Fiscal Monitor goes up to 2025 as shares of GDP. Its Government Finance
  Statistics, on DBnomics, stop in 2023, and DBnomics last took them up in August 2025. Where both speak, they agree.
- **Two years of interest typed by hand.** 2024 is the Treasury's. 2025 is computed: the 2024 share of GDP plus the rise the
  Treasury announced, because its bulletin could not be read here.
- **A replay that stops in 2023**, the last year whose net borrowing is published.
- **A debt that follows the central bank's rate.** The model splits debt into what reprices at once and the rest. Elsewhere
  the first part is debt issued for a year or less; here it is the 48 % whose rate floats, whatever the date it falls due.
- **A long rate the OECD does not forecast.** It is typed in `calibrage.toml`: the current ten-year rate, then the OECD's
  short rate plus the same gap. A test fails when the OECD's rate moves, so that the line is written again.
- **Transfers without a named receiver.** The source says what a level pays to "other levels", not which, so the ledger
  sends it through government as a whole.

## What cannot be compared as is

| | France | United States | South Korea | Japan |
|---|---|---|---|---|
| Debt, by default | Maastricht: deposits, securities, loans | all liabilities but pensions | all liabilities but pensions | all liabilities but pensions |
| Debt 2025, % of GDP | 116, or 124 in the scope of the others | 124 | 53 | 206 |
| Last year of debt | 2025, extract | 2025, extract | 2025, read in the press and rounded | 2025, extract |
| Last year of government accounts | 2025 | 2025 | 2025 | 2024, so the projection starts in 2025 |
| Interest | as published | without what is imputed on public pensions, 0.6 point of GDP | as published | as published |
| Do the accounts balance? | yes | no: gaps of up to 0.7 point of GDP for income, 4.4 for finance | yes | nearly: up to 0.3 point for income |
| Who lends to whom | published | not at the OECD | not at the OECD | not at the OECD |
| Deficit ahead | Senate | IMF | IMF | IMF |
| Growth and rates ahead | Government, Senate | OECD, then IMF | OECD, then IMF | OECD, then IMF |
| Multipliers | French estimates | French estimates, for lack of better | French estimates, for lack of better | French estimates, for lack of better |

`python lancer.py pays parametres/base-commune.toml` counts debt the same way everywhere.

**Germany and Italy** read the same tables as France, so everything France publishes is there, with these differences:

| | Germany | Italy |
|---|---|---|
| Debt 2025, % of GDP | 63 | 137 |
| Debt in the wider scope | not published: the OECD's total is the Maastricht one, without trade credits | same |
| Who lends to whom | loans from 2010, the rest from 2013 | loans from 2010, the rest from 2012; shares that financial companies hold in each other are withheld |
| Do the accounts balance? | yes, but for 13 M EUR in 2015 in the financial balances | yes |
| Deficit, growth and rates ahead | IMF, OECD | IMF, OECD |

No definition covers every country: `base-maastricht.toml` leaves South Korea and Brazil out, `base-commune.toml` leaves Germany and
Italy out. A missing country is named, never estimated.

France in the wider scope: OECD, quarterly public sector debt, end of 2025, 3,713 bn EUR.

## Where the model does not hold yet

Each check says what it judges: published figures compared with each other ("source"), or the model compared with an
outside estimate ("calcul"). Tolerances have not moved since the first version.

- **France.** All four checks pass, one of them narrowly: a point more on rates costs 49 bn EUR of interest in 2035, against
  40 at the Senate, 22 % too much for 25 % allowed. The model borrows to pay that extra interest; if it did not, it would
  find 38. Whether the Senate counts it is not known.
- **South Korea.** Rates, growth and balances alone would have brought the debt to 23 % of GDP in 2025; it was 53 %. Money
  was borrowed without paying for a deficit. The pension funds' surplus, invested, explains 17 points. The government's
  other claims, where its lending is probably filed since the OECD shows no loan by it, bring the total to 54 %. The two
  may overlap, and single years still miss by up to 4.7 points. The 2031 projection stays 6.6 points under the IMF's.
- **United States.** On the debt held by the public, the one the Congressional Budget Office counts, a rate rise adds 4.5
  points of GDP against its 4.2. On the whole public debt it adds 5.9: the first comparison mixed two debts. The 2025 deficit
  is 6.5 % of GDP at the OECD's accounts and 7.1 % at the IMF. The 2031 debt is 1.5 points under the IMF's, just outside what is allowed.
- **Japan.** The first projected year, 2025, comes within 1.5 points of the debt since published. A rate rise costs 4.8
  trillion yen in 2029 on ordinary government bonds, against 3.8 for the Ministry of Finance: 26 % too much, for 25 %
  allowed. The gap is 1.3 trillion in 2027 and 1.0 in 2029: the model is about a year early, not too sensitive. The
  ministry counts payments of the fiscal year and the model counts interest as it accrues, which may explain it but is not
  proven. The 2031 debt is 8 points above the IMF's.
- **Italy.** All checks pass since December 2026: the 2031 debt is 1.1 points below the IMF's, for 1.5 allowed. The housing tax credits of 2020 to 2024 are still
  being paid, which raises the debt in 2026 and 2027 without raising the deficit: `[placements]` in its calibration counts
  them since December 2026, and the gap was 4.6 before. Growth after 2028, below, took it from 1.8 to 1.1. The IMF starts from a higher debt in 2025, worth 0.3 of what is
  left. Its answer to the European Commission's adverse scenario is close: 12.6 points of GDP in 2036 against 13.5, and 6.7 against 6.9 for Germany.
- **Brazil.** One point on the central bank's rate adds what the central bank says, about half a point of GDP in a year. The
  2031 debt is 3 points above the IMF's, against 5 below before its cash was counted. The replay ends 2.1 points under the published debt in 2023: net borrowing
  probably leaves out part of what inflation and the exchange rate add to indexed debt. The creditors' total misses the debt by up to 6.5 points
  of GDP (2019): one publication values securities at the market and the other at face value, which may not explain it all. The debt is
  the IMF's, 93 % of GDP in 2025; Brazil's own figure, 78.7 %, leaves out part of the securities its central bank holds.
- **Pension surpluses.** Japan supports the reading made for South Korea without completing it: since 2016 the surplus of
  social security covers 7 of the 10 points borrowed beyond the deficit there, and 15 of 27 in South Korea.

**Growth after the OECD's horizon** (2029 on, every country but France) was growth in volume plus consumer prices. GDP has its
own prices, so that sum missed the growth published for 2011 to 2025 by 0.3 to 1.7 points a year on average. It is now the
IMF's GDP in value, rebuilt from its two published factors, which misses it by less than 0.2. The same rule holds for the six
countries, and does not please them all: the 2031 debt comes nearer the IMF's for Italy and Japan, moves away by 0.4 for Germany,
0.7 for South Korea and 1.7 for Brazil, and stays put for the United States.

**What was left was borrowing beyond the deficit.** With that growth, the IMF's own debt, deficit and GDP say how much it adds
each year from 2026 to 2031 without a deficit, in points of GDP: nothing for Germany and Japan, 0.5 for Italy, 0.7 for the
United States, 1.1 for Brazil, 3.3 for South Korea. Its amounts are not copied here: a check that borrows its answer checks
nothing. A cause of our own is looked for instead, and tried on the past first.

**Cash and loans are two.** Brazil's governments held 26 % of GDP in deposits in 2023. They earn interest, which lowers the
deficit but stays on the account: the debt does not fall by as much. American governments have lent 10 % of GDP, to students
for instance, and lending is not a deficit either. In `[placements]`, `depots_gardes` and `prets_gardes` say what share of
each keeps its weight as the economy grows, 100 % or any other figure; the amounts are read in the extracts. Each is used
where it brings past debts nearer than without it, three years out and five, on top of what is already used, and does not
miss a year already published.

| Error on past debts, 3 and 5 years out | Before | Deposits | Loans | Both | Used |
|---|---|---|---|---|---|
| Brazil | 3.9 and 6.4 | 2.2 and 2.0 | 3.0 and 4.5 | 2.6 and 3.2 | deposits |
| United States | 2.6 and 3.4 | 2.6 and 3.0 | 2.3 and 2.4 | 2.3 and 2.6 | loans |
| South Korea, pension surplus counted | 4.1 and 6.5 | 3.5 and 4.4 | it lends nothing | | deposits |
| Japan, pension surplus counted | 2.9 and 4.5 | 2.7 and 3.4 | | | none: 2025 would come out too high |
| Germany | 2.2 and 3.2 | 2.3 and 2.3 | 2.3 and 2.5 | 2.6 and 2.4 | none: worse at three years |
| Italy | 2.9 and 4.0 | 3.1 and 4.5 | 3.2 and 4.7 | 3.4 and 5.1 | none: worse |
| France | 1.9 and 2.6 | 2.0 and 2.3 | 1.9 and 2.3 | 2.4 and 2.2 | none: loans gain 0.04 point at three years, too little to tell |

These errors take the balances that the projection continues, the IMF's for every country but France. An earlier version took
the OECD's, whose American deficit was up to a point of GDP larger until 2021, and wrongly concluded that nothing should be
added for the United States. Loans bring its 2031 debt to 143.5 % of GDP, against 145.0 at the IMF: 1.53 points away for
1.5 allowed, so the check still fails. Deposits on top would make it pass, and are left out because they do worse on the past.

`python lancer.py ecarts` splits what separates each 2031 debt from the IMF's between the starting point, growth, the deficit
and the rest. In the four countries that fail, nearly all of it is the rest:

- **United States**, 1.5 points under. The IMF's [2026 report](https://www.imf.org/-/media/files/publications/cr/2026/english/1usaea2026001.pdf)
  adds 0.6 point of GDP a year of interest earned and not used to lower the debt; the loans above add 0.3 to 0.6.
- **South Korea**, 6.6 under, 7.7 before. The government's own plan now gives 2026 to 2030 (`plan_budgetaire.toml`): its debt
  rises by more than its deficit, by 4.6 % of GDP in 2027 alone, when a new fund stores the taxes of the chip boom. The plan
  borrows little beyond its deficit from 2029, where the IMF keeps 3 % a year; it gives no reason that we found.
- **Japan**, 8.4 over. The IMF's [2026 report](https://www.imf.org/-/media/files/publications/cr/2026/english/1jpnea2026001.pdf)
  sets to zero what is borrowed beyond the deficit. We keep the pension surplus, invested and not used to repay: without
  it, past debts would have been missed by 4.1 and 7.2 points instead of 2.9 and 4.5.
- **Brazil**, 3.0 over. The IMF expects the State to use the interest on its deposits to borrow less. On the past, the
  opposite holds, as the table shows.

`python lancer.py recul` tries the assumption behind every projection, a debt that rises by its deficit alone, on every past
year. Adding the recent pace of borrowing beyond the deficit does worse in France, Germany, Italy and the United States, and
better in the other three. That pace is not used: it says nothing of its cause.

## Spending, taxes, population and living conditions

`structure.py` reads the same OECD tables for every country, frozen in `<code>/structure/`: public spending by function
(COFOG codes, `GF01` to `GF10` and their detail) and by kind, taxes by category, population by age up to 2070, and nine
indicators to read beside the debt. `python -m packs.structure kr` refreshes one country; a new one is a line in `PAYS`.

A plan can lower the debt and worsen the rest: the indicators are shown side by side and never merged into one score.
Not every series is up to date: emissions stop in 2022 for the United States, poverty in 2021 for Japan.

## Branches of activity

`<code>/branches/pays.toml` is all a country needs: its OECD code and the years. `python -m packs.ocde_branches <code>` then
freezes the tables beside it. France, Germany and Italy (2019, 2021, 2022) and the United States (2021, 2024) are in. Germany does not
tell the OECD what is imported: its table is Eurostat's, read on DBnomics (`eurostat_branches.py`), where a branch is everything that
makes its product. Its emissions follow branches of firms, so the two are close, not identical. South Korea publishes no
such table at the OECD; Japan's does not tell imports from home products, so neither is in.

## Households

`menages.py` reads the OECD's distributional accounts, by fifth of income and by kind of household, frozen in `<code>/menages/`.
France only, 2022: neither the United States nor South Korea gives, for its latest year, households by income and kind together.
By kind of household the published amounts per consumption unit are divided by the whole country's units, so they are not used.

## What belongs to no country

`monde/` is not a country. `pays.toml` lists the countries the world layer knows, with ISO codes for the country and its
currency. `python -m packs.monde.extraire` freezes, for all of them at once, the OECD's table of who sells how much to whom
(goods and services, millions of US dollars, 2015 to 2024) and each country's exports, imports and GDP. The table is
balanced by the OECD: what one country reports as sold is what the other reports as bought.

The same command freezes who holds whose public debt (the IMF's survey of portfolio investment, read through DBnomics:
government debt securities of one country held by another's residents, in US dollars) and end-of-year exchange rates
(the IMF's International Financial Statistics; `monnaies.toml` says under which area each currency is read).
`python -m packs.monde.extraire creances changes` freezes the tables named and leaves the others as they are.

`biens_communs.toml` describes what every country draws on: for the carbon budget, what is left before each temperature
and the table of yearly emissions (`python -m packs.monde.extraire emissions`, Our World in Data after the Global Carbon
Budget).

To link one more country: a line in `pays.toml`, the extraction again, and its name in a scenario of `scenarios/monde/`.
Countries are linked over the years they share.

`unions.toml` lists currency unions: their currency, the OECD's code for their GDP, and the members that have a pack.
A union's budget rules sit there too, as data: the ceiling on the deficit and the fall asked of the debt, with their source.

## Grants, commune by commune

`fr/dotations/` holds, for each French commune, its inhabitants, its current receipts and each part of the State's general
operating grant in 2025, for `modules/dotations`: `python -m packs.fr.dotations_communes`.

## Members of a level

`fr/etages/` holds France's regions and departments one by one, for `modules/etages`: an `etage.toml` that describes the
level, and each member's accounts of 2025 frozen by `python -m packs.fr.etages regions departements`. Accounts are cut to
the six digits the reading needs, and lines with nothing on them are left out.
`fr/etages/communes/` and `groupements/` are frozen the same way (`python -m packs.fr.etages communes groupements`), but
a member there is all the communes, or all the groupings, of one department added up.
`fr/etages/groupements_un_a_un/` and `communes_une_a_une/` hold each grouping and each commune, tied by the official map of
communes read on geo.api.gouv.fr, and are frozen by `python -m packs.fr.un_a_un`.
`fr/dotations/formule/` holds what the legal formula of the State's grants reads of each commune, last year's amounts on this
year's map, and what each was paid (`python -m packs.fr.dgf_criteres`; `colonnes.toml` names each column's source).
Names come from the official geographic code of Insee. `packs/fr/dgf_dire.py` says in plain French why a commune gets each part or not.
`us/etages/etats/` holds the fifty state governments of the United States the same way, frozen by
`python -m packs.us.etages etats` from two files of the Census Bureau and one of the Bureau of Economic Analysis.
`us/etages/comtes/`, `villes/`, `communes/`, `districts_scolaires/`, `districts_speciaux/` and `collectivites/` hold its
local governments by kind, one member a state, added up from the Census Bureau's item codes of 2022 by the formulas each
`etage.toml` writes. They have no reader of their own: `packs/etages_par_fiche.py` reads any source that is a long table of
amounts by member and item, of fixed width or CSV, from what the level's file says under `[lecture]`
(`python -m packs.etages_par_fiche us/etages/comtes`). It also adds up accounts kept by a chart of accounts, from the rules
a level's file names under `[plan]`: France's regions and departments are read that way.
`monde/etages/ue/` describes the member States under the European Union the same way; `packs/monde/etage_union.py` reads
what each pays from `organisations/ue`, what the Union spends in it from the frozen table `budget_union`
(`python -m packs.monde.extraire budget_union`, the Commission's workbook read in a public copy), and its accounts from
its own engine.
