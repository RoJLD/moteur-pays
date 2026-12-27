# Levels

What sits between two levels of government: regions and their State, countries and their union. A level holds three things
and no behaviour of the economy: the addition of its members' accounts, the money that goes up and down, and the rules that
bind the members.

```
python lancer.py etages             # the State cuts its grants to the regions by 10 %
python lancer.py etages controles   # the four checks
```

`etage.py` knows no country, no kind of member and no grant. A level is described in a folder of `packs/`, by an
`etage.toml`: who the members are, who is above them, the kinds of transfer, the rule and its source, and the module that
reads the members' accounts. For France, `packs/fr/etages.py` reads regions and departments with the rules of
`packs/fr/local`. A scenario of `scenarios/etages/` names the level and the share cut of each kind of transfer.

No behaviour is modelled: a member that receives less is read as it stands. There is no published table of trade between
French regions, so what a region's spending does to activity, there or next door, is not computed.

## What the first run gave

Fourteen regions, main budgets of 2025: 31.4 billion euros of current receipts, of which the State hands over 15.9 billion
as a share of VAT, 1.1 billion as grants and 0.9 billion as contributions.

Written before the run: a cut of 10 % of the grants puts no region under the rule, costs each mainland region under 1 % of
its current receipts, and more in Guadeloupe and La Réunion. It held: 0.04 % in Île-de-France to 0.58 % in
Hauts-de-France, 1.05 % in Guadeloupe and 1.12 % in La Réunion, and every region still covers its current spending and
the principal it repays.

One thing was settled after a first look, and is said here. Read whole, account 16 had Hauts-de-France repaying more
than it saves. 169 million of it was a cash line drawn and paid back within the year (account 16449): it is now left out
of the principal repaid, with accrued interest, for every member.

What the run shows beyond the hypothesis: grants are no longer the lever. The share of VAT is fourteen times larger. A
cut of 6 % of it would bring the net savings of Hauts-de-France to zero; for the other mainland regions it takes 15 to
32 %.

## The share of VAT, and the departments

A cut of 10 % of the regions' share of VAT leaves Hauts-de-France alone unable to cover the principal it repays with its
savings, and no region in deficit on current spending. That was not a blind guess: the first run had shown each region's
margin.

The same cut on the 95 departments was written blind: more than a quarter would no longer cover their principal, fewer
than five would fall into deficit on current spending. It held: 28 of 95, and one. Ten departments do not cover it before
any cut.

```
python lancer.py etages scenarios/etages/tva-moins-10.toml
python lancer.py etages scenarios/etages/departements-tva-moins-10.toml
```

## The same level between the States and the Union

A level also carries what members pay upward. `packs/monde/etages/ue` describes the 27 member States under the European
Union: what each pays into the budget of 2026, by kind, from the ledger of `packs/organisations/ue`, and the 3 % deficit
rule. A State's own receipts, spending and GDP are those its engine projects for the year; only France, Germany and Italy
have one in euros, so the rule is read on three members of 27.

```
python lancer.py etages scenarios/etages/ue-ressource-rnb-plus-10.toml
```

Written before the run: a rise of 10 % of the resource based on national income costs each of the three 0.06 to 0.08
point of GDP of deficit, within 0.01 point of each other, and Italy stays under 3 %. It held: 0.068 to 0.070 point, and
Italy goes from 2.90 to 2.97 %. Written too: it would take a rise of more than 50 % to take Italy past 3 %. **It did not
hold**: 15 % is enough.

Money comes down too: what the Union spent in each State in 2025, its recovery plan apart, from the Commission's
"EU spending and revenue" workbook, read in a public copy because the Commission's site cannot be reached from here.

```
python lancer.py etages scenarios/etages/ue-depenses-moins-10.toml
```

The Union spends 10 % less in every State and hands the 13.4 billion euros back by lowering the resource based on
national income, by 10.2 %. A scenario names the payment the saving goes back through with `rendu`; the level works out
the fall that gives back exactly what the cuts take. Written before the run, when the spending in Germany, France, Italy
and Poland had been read and nothing computed. **Three of its four parts did not hold.**

- Fewer than ten States gain: ten do, so no. Germany +2.05 billion, the Netherlands +0.55, France +0.53, Italy +0.28,
  then Sweden, Austria, Denmark, Ireland, Spain and Finland.
- Germany gains most, under 2 billion: it gains most, but 2.05 billion.
- Poland loses most in euros: no, Belgium does (0.74 billion), then Poland (0.66), Romania (0.59) and Greece (0.39).
- Against national income, the three biggest losers are among Bulgaria, Latvia, Lithuania, Hungary, Greece and Croatia,
  each losing over 0.15 %: Latvia (0.28 %) and Lithuania (0.18 %) are, but the first is Luxembourg (0.41 %), which was
  not on the list.

Belgium and Luxembourg were not looked at before writing. The table has one figure of spending a State and does not
split it; that the Union's own institutions sit in both is a likely reason, not one read in the data.

What the Union spends in a State mostly goes to farms, regions and firms, not through the State's accounts: a cut is
read on what each member gets and pays, never on its deficit. Only the fall of the payment reaches the deficit, 0.07
point of GDP for each of the three that have an engine. The balance shown is spending of 2025 less payments of 2026,
customs duties included: it is not the Commission's own "operating balance". The recovery plan, 40 billion paid for by
the Union's borrowing, is a kind of its own and is left untouched here. Nothing says what the Union does with the money
beyond the State it lands in.

## The states of the United States under the federal government

`packs/us/etages/etats` describes the fifty state governments: their general revenue and their general spending less
capital outlay in fiscal year 2023, from the Census Bureau's survey of state government finances, what the federal
government hands each by purpose, from the item codes of the same survey, and each state's GDP from the Bureau of
Economic Analysis. The level's code did not change: only what is printed now follows each level's own description.

```
python lancer.py etages scenarios/etages/us-aide-sociale-moins-10.toml
```

The federal government hands the states 1 100 billion dollars, 36 % of their general revenue, and two thirds of it is
public welfare, Medicaid first. The scenario takes 10 % off that part. Written before the run, when the totals of the
fifty states together and the accounts of Alabama, Alaska and Arizona had been read; the first two figures below follow
from those totals by plain arithmetic and are no forecast. **Every part held.**

- The states lose 72 billion together, 2.4 % of general revenue: 71.7 billion, 2.36 %.
- From under 1.5 % to over 3.5 % by state: 0.74 % in Wyoming to 3.93 % in Arizona.
- At least three of the five hardest hit among New Mexico, Kentucky, West Virginia, Louisiana, Mississippi, Arizona and
  New York: Arizona, Louisiana and Kentucky are, with Nebraska and Oklahoma, which were not on the list.
- At least three of the five least hit among Wyoming, North Dakota, Alaska, Hawaii and Utah: Wyoming, North Dakota and
  Hawaii are, with Kansas and South Dakota.
- Fewer than ten states spend more than their general revenue before the cut, and it adds fewer than five: two before,
  California and New Hampshire, and three more after, Arizona, Colorado and Illinois.

Against the size of its economy New Mexico loses most, 0.71 % of GDP, then West Virginia and Kentucky.

What limits the reading: almost every state must balance its operating budget, but on its own budget and by its own
measure, which no common source gives. The balance read here is the Census Bureau's, the same for all, and is no
state's legal one. Capital outlay taken off spending holds the little that state utilities invest. GDP is of the
calendar year, accounts of fiscal years that mostly end in June. Counties, cities and school districts are another
level, not read. Social insurance funds, utilities and liquor stores are left out.

One check fails and is left failing: for California and Idaho the item codes give 4.5 and 0.8 billion dollars more
received from other governments than the table of totals does. The two files were not revised on the same date. Nine
other states differ too, by 16 million at most, and the fifty add up to the line published for all of them. The
scenario reads the item codes.

## Checks, written before the first run

1. **Addition.** The regions read one by one give back, account by account, the total of the regions already frozen in
   `packs/fr/local`. Judges the sources.
2. **Mirror.** What the State says it pays the regions is what the regions say they receive from it. Judges the sources.
3. **Off.** With no cut, every region has the figures of its own accounts. Judges the calculation.
4. **Another member.** Departments take the regions' place without a change to the level's code. Judges the calculation.

For the regions, three pass. The mirror is incomplete and says why: the State's budget in `packs/fr/budget` has one line for all local
authorities together, 45.2 billion euros, and does not say what goes to regions. Regions say they receive 17.9 billion of
current transfers from the State.

## Limits

- The rule read is that loans pay for investment only. The source asks for "own resources" to repay the principal and does
  not list them: here savings alone count, which is the harder reading.
- Main budgets only. Corsica, Martinique and Guyana are single authorities with a department's tasks too, and are left out.
- One year, 2025. Accounts are those of the year as closed, not the budget as voted.
- Money that members pay each other is counted on both sides when they are added up.

For the Union, two pass: the 27 members add up to the published total of 184.5 billion euros, and with no change each
keeps its accounts. The mirror has one source only: the copy of the Commission's table has no line of total to set the
27 against. No other kind of member is named.
