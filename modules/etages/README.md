# Levels

What sits between two levels of government: regions and their State, countries and their union. A level holds three things
and no behaviour of the economy: the addition of its members' accounts, the money that goes up and down, and the rules that
bind the members.

```
python lancer.py etages             # the State cuts its grants to the regions by 10 %
python lancer.py etages controles   # the four checks
python lancer.py etages reforme=reformes/cotisations-contre-tva.toml   # what a national reform does to the levels below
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

## A national reform, down to local budgets

`reforme.py` reads any file of `reformes/`. Regions, departments, communes and groupings live on a share of VAT that follows what the
tax brought the year before. A reform moves it by the measure itself, then by what households buy, prices included, from the circuit.
One point of GDP more of VAT adds 14 % to their share, 11 % by 2035 once households have bought less: 5.6 billion euros.

- They keep the whole gain here. The law for 2027 takes part of it back from all but the regions, by the inflation of the year.
  Nothing says what the State would do with a change of the rate itself.
- What households buy stands for the whole base of VAT; what public bodies and exempt firms pay is taken to move with it.
- Grants stay as they are, and no authority reacts.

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
state's legal one. Capital outlay is taken off spending once what utilities and liquor stores invest is taken off it,
since that part is not in general spending; this was settled after the first run and changes no state's reading. GDP is of the
calendar year, accounts of fiscal years that mostly end in June. Counties, cities and school districts are another
level, not read. Social insurance funds, utilities and liquor stores are left out.

One check fails and is left failing: for California and Idaho the item codes give 4.5 and 0.8 billion dollars more
received from other governments than the table of totals does. Nine other states differ too, by 16 million at most,
and the fifty add up to the line published for all of them. The scenario reads the item codes.

Looked at again since: the gap is not peculiar to these two states or to this line. For the six states looked at, the state's own
record in the file of units carries the same amounts as the file by item code, so the gap is between two publications,
not inside one. The table of totals is dated September 2025, the files by code July 2026, and the survey's methodology
says published figures are revised each year for two years. Capital outlay differs between the two in 17 states. No
later table of totals is published to confirm that revisions are the whole story, so the check stays failing.

## Below the states: counties, cities, school districts

Four more files, no new code in the level: `packs/us/etages/comtes`, `villes`, `districts_scolaires` and
`collectivites` for all local governments together. A member is every government of one kind in one state, added up by
the Census Bureau, for 2022, a year when every government is counted. Receipts and spending are added up from item
codes by formulas written in each file, because no table by kind of government is published to read them from.

```
python lancer.py etages scenarios/etages/us-districts-scolaires-etat-moins-10.toml
python lancer.py etages scenarios/etages/us-comtes-etat-moins-10.toml
```

School districts draw 400 of their 728 billion dollars of receipts from their state. Each state hands its districts
10 % less. Written blind, before any figure of school districts or of one state had been read. **Four parts held, two
did not.**

- They lose between 4 and 5.5 % of receipts together: 5.50 %, at the very edge.
- Fewer than 46 states have school districts in the file: 45. Alaska, Hawaii, Maryland, North Carolina and Virginia
  have none of their own, schools there belong to the state, a county or a city.
- From under 3 % to over 7 % by state: **no**, the least hit is Rhode Island at 3.15 %; the most is Vermont at 9.75 %.
- At least two of the five hardest hit among Vermont, New Mexico, Idaho, Minnesota, Washington, Kansas, Arkansas and
  Delaware: four are, Vermont, Arkansas, Washington and New Mexico, with Nevada.
- At least two of the five least hit among Illinois, Nebraska, New Hampshire, South Dakota, Texas, Pennsylvania and
  Missouri: two are, New Hampshire and Nebraska, with Rhode Island, Connecticut and New Jersey.
- Districts of fewer than ten states spend more than their receipts before, of more than fifteen after: seven before,
  but **ten after, not more than fifteen**.

Counties, written blind too: they lose between 2 and 4 % together, less than school districts. It held: 2.62 %.

The mirror is a real one here: the states' own codes say what they hand school districts, state by state. Together
they say 396 billion and districts say 400, but only 7 states of 45 agree within 1 %, and Nevada, Montana and Arkansas
are off by a quarter or more. The check fails and is left failing; fiscal years that do not match and money classed
differently by the two sides are likely reasons, not ones read in the data. For counties and cities the states do not
say what they hand each kind, and the mirror says so.

What limits the reading: a member is a sum over a state, not one district; the formulas are our reading of the codes,
within 0.2 % of the published table for receipts of all local governments in 2022 but 2.7 % above it for spending;
federal money that reaches schools through the state counts as the state's; no rule is read, the source speaks of
states only.

## Levels hung from one another

A level's file can say which level it hangs from, under `[liens]`: the kind of money that comes from it, and which
member above each of its members belongs to. A file can name several. `modules/etages/chaine.py` then lets a change at
the top come down: a scenario of `scenarios/chaines/` is an ordinary scenario on the top level, plus one `[[descend]]`
for each step, which says what share of its loss a member takes off what it hands its own members. A step can start
from any level something has already come down to, so a chain can be as long as the files allow. The layer still names
no country and no kind of government.

```
python lancer.py etages scenarios/chaines/us-aide-sociale-descend.toml
python lancer.py etages scenarios/chaines/us-aide-sociale-descend.toml controles
```

The federal government hands the states 10 % less for public welfare; each state passes half of its loss on to its
school districts and a fifth to its counties. Those shares are the scenario's assumption: no source says what a state
would do. Written before the first run of the descent, when each state's loss and the receipts of all districts and
all counties together were known. **Of six parts, one held and one came close.**

- Districts lose about 4.9 % of receipts together: **no, 4.51 %**. Five states have no school districts of their own
  and keep that share, and three states would take off more than they hand their districts.
- Counties lose about 2.6 %: close, 2.50 %, a little under for the same reason.
- The hardest hit districts are Arizona's, over 8 %: **no**. Arizona's lose 8.8 %, but Tennessee's lose 61 %,
  Connecticut's 39 %, Rhode Island's 32 % and Massachusetts' 28 %.
- At least two of the five hardest hit among New Mexico, Kentucky, Louisiana, New York and Oklahoma: **none**.
- Districts of more than twelve states then spend more than their receipts, against seven before: **eleven**.
- Two states are left in deficit, the two that were before the federal cut: yes, California and New Hampshire.

What the run teaches is where hanging levels from one another stops making sense. In Tennessee, Connecticut, Rhode
Island and Massachusetts most schools belong to a city or a county, and the few independent districts are small: half
the state's loss lands on a sliver. A share of the loss, the same for every state, is too blunt a rule; one in
proportion to what each state hands each kind of government is the obvious next one, and was not tried after seeing
this.

The next rule was then written and run as a scenario of its own, its hypothesis committed first and not blind, since
the first chain was known:

```
python lancer.py etages scenarios/chaines/us-aide-sociale-descend-en-proportion.toml
```

Each state passes on 70 % of its loss, split between its school districts and its counties in proportion to what it
hands each (`[repartit]` in the scenario, in place of a share for each step). **Three parts of six held.**

- Districts lose 4.7 to 5.2 % together and counties 2.3 to 2.7 %: yes, 5.09 % and 2.34 %.
- Districts of nine to twelve states then spend more than their receipts: yes, eleven.
- No state's districts lose more than 12 %: **no**. Tennessee's fall from 61 % to 8 %, but Connecticut's still
  lose 39 %, Massachusetts' 38 % and Rhode Island's 32 %.
- At least two of the five hardest hit among Arizona, New Mexico, Kentucky, Louisiana and Oklahoma: **no**, only New
  Mexico, after Connecticut, Massachusetts, Rhode Island and Maine.
- No state takes off all it hands: **no**, Connecticut and Rhode Island take everything off their districts.

The proportion mends Tennessee, where counties run the schools and are in the chain. It does not mend New England:
Connecticut and Rhode Island have no counties, their schools belong to towns, and towns are not in the chain, so the
whole share still lands on a few districts. A proportion is only as good as the list of levels it is taken over.

So cities and townships were added, townships with one more file, `packs/us/etages/communes`, and a third scenario,
its hypothesis committed first. No figure of cities or townships had been read; the two earlier chains were known.

```
python lancer.py etages scenarios/chaines/us-aide-sociale-descend-quatre-sortes.toml
```

Same cut, same 70 %, split over school districts, counties, cities and townships. **Every part held.**

- Districts lose 3.8 to 4.5 % together and cities 0.8 to 2 %: 4.26 % and 1.15 %. Counties lose 1.98 %, townships 1.36 %.
- No state's districts lose more than 12 %, Connecticut's and Rhode Island's under 10 %: the most is New Mexico at
  10.9 %; Connecticut 4.2 %, Rhode Island 3.5 %, Massachusetts 4.5 %, Tennessee 5.9 %.
- At least three of the five hardest hit among Arizona, New Mexico, Kentucky, Louisiana, Oklahoma, West Virginia and
  Maine: four are, New Mexico, West Virginia, Kentucky and Oklahoma, with Arkansas.
- No state takes off all it hands one kind of government: none does.
- Districts of eight to ten states then spend more than their receipts: ten, against seven before.

With every kind of general government in the list, the outliers go: what New England's towns and cities receive for
their schools now takes its share. Special districts are still left out, and so is the District of Columbia, which
has no state above it.

## The same chain in France: the Union, the State, regions and departments

The State is no member of a level in France itself: it is France, one of the 27 members under the Union. The files of
the regions and of the departments now say they hang from that one member, and that what comes from it is of three
kinds. So a link can name one parent for every member and several kinds of money; among several members below, and
among kinds, a cut is taken in proportion to what each gets.

```
python lancer.py etages scenarios/chaines/ue-france-collectivites.toml
```

The Union raises the resource based on national income by 10 %, which costs France 2.13 billion euros, and the State
passes 70 % of it on to its regions and departments in proportion to what it hands them, 17.9 and 30.7 billion. The
share is the scenario's assumption. Written before the run, when the cost to France and the regions' accounts were
known and what the State hands departments was not. **Four parts of five held.**

- Regions lose 1.5 to 2.2 % of current receipts together, departments 0.8 to 1.6 %: 1.75 % and 1.25 %.
- No region falls under the rule: none does.
- The hardest hit region is Hauts-de-France, Guadeloupe or La Réunion: Hauts-de-France, 1.96 %. Guadeloupe and La
  Réunion are the two least hit, so two of the three names were wrong and the sentence held by the third.
- Eleven to fourteen departments no longer cover the principal they repay, against ten before: **no, eighteen**, and
  one no longer covers its current spending.
- France's deficit read by the 3 % rule improves by less than 0.06 point of GDP against the rise alone: 0.049 point,
  from 5.47 % to 5.42 %.

Three levels and two years are in it: the Union's payments are those planned for 2026, the State's
accounts those its engine projects for 2026, the authorities' accounts those closed for 2025. Communes and their
groupings are not in this chain; the next one has them.

### With communes and their groupings

```
python lancer.py etages scenarios/chaines/ue-france-quatre-niveaux.toml
```

`packs/fr/etages/communes/` and `groupements/` are two more levels under the same member, France. A member there is not
one commune but **all the communes of one department added up**, and likewise the groupings that raise their own taxes:
the level's file names the column that tells members apart (`cle = "ndept"`), and the code that freezes accounts groups
by it. There are some 35 000 communes, and each one's accounts would take hundreds of megabytes. So nothing here says
anything of a single commune: a department whose communes cover their debt together can hold many that do not. Members
carry the department's code as the dataset writes it, not its name. Paris is among the communes, as the dataset files it,
though it also does a department's tasks.

Same rise, same 70 % passed on, now shared among four levels in proportion to what the State hands each: 17.9 billion
to regions, 30.7 to departments, 18.5 to communes and 23.0 to groupings. Written before any account of a commune or of
a grouping was read; what the State hands them was guessed from memory at 18 and 28 billion. **Every part held.**

- Regions lose 0.7 to 1.1 % of current receipts together, departments 0.5 to 0.8 %, communes 0.2 to 0.5 %, groupings
  0.6 to 1.3 %: 0.94 %, 0.67 %, 0.29 % and 0.71 %.
- Twelve to fifteen departments no longer cover the principal they repay, against ten before and eighteen when two
  levels bore the cut: thirteen. One still falls short of its current spending.
- Communes added up by department cover current spending and principal everywhere, before and after: they do.
- Groupings of fewer than five departments no longer cover their principal: one, those of department 033.

Communes lose least because the State's money is a smaller part of what they live on: 18 % of their current receipts,
against 43 % for groupings and 57 % for regions. The communes of department 092 lose 0.06 %, the groupings of
department 075 lose most, 1.13 %.

Not here: syndicates without taxes of their own; annex budgets. What communes and their groupings pay each other is read
in the next part.

### Between groupings and communes

```
python lancer.py etages scenarios/chaines/fr-groupements-communes.toml
python lancer.py etages scenarios/chaines/fr-groupements-communes.toml controles
```

A level's file can name another level it trades money with, under `[voisins]`: the kinds of money, and the accounts on
which each side writes it. A link can then carry that money, and a member finds its parent by the code both sources file
it under (`parent = "meme_cle"`). In 2025 groupings paid communes 11.45 billion euros of compensation for the taxes they
took over, 0.93 billion of solidarity grant and 0.12 billion of other current money.

The State takes 10 % off its grants to groupings, and each takes back half of its loss on the solidarity grant alone: the
compensation is owed, and a grouping lowers it by itself only when its own tax base falls. The French totals had been seen
before writing, no department had. **Three parts of five held, one half held, one did not.**

- Groupings lose 0.6 to 0.9 billion together: **no, 0.94**. Communes bear 0.2 to 0.35 billion of it, under 0.5 % of their
  current receipts: yes, 0.34 billion and 0.33 %.
- In more than thirty departments the solidarity grant is too small to take back half the loss: yes, 48 of 101, of which
  13 pay none. Groupings keep 0.59 billion of the 0.94.
- Nowhere do the communes of a department, added up, fall into deficit on current spending: they do not.
- Both sides agree on the compensation within 1 % in more than 70 departments: **no, 57**. The widest gaps are around
  Paris: yes.

The mirror fails department by department and is left failing, but its large gaps are explained. The Greater Paris
metropolis is filed under Paris and pays communes of the departments around it: 2.39 billion too much there, 2.33
missing in 092, 093 and 094. The ministry files the metropolis of Lyon among the groupings, but our pack counts it with
the departments, whose tasks it has: its accounts show 213 million of compensation and 32 of solidarity grant, which is
what the communes of 069 get beyond what their groupings pay. With Lyon added, the two French totals of compensation
agree within a million euros, 11 666 on each side.

So this run says nothing sound of the communes around Paris and Lyon; the next one does. The files do not say either
whether a grouping may lower its solidarity grant: some must pay one.

### Groupings and communes one by one

```
python lancer.py etages scenarios/chaines/fr-groupements-communes-un-a-un.toml
python lancer.py etages scenarios/chaines/fr-groupements-communes-un-a-un.toml controles
```

The same cut, on 1 266 groupings, Lyon included, and 34 859 communes, each under its own grouping. The groupings lose 984
million, pass 263 on to their communes and keep 721. **Of the four parts of the hypothesis, two held and two did not.**

- Communes bear 180 to 290 million: yes, 263, or 0.26 % of their receipts. The run by department said 343, because adding
  up hides a grouping that pays no solidarity grant behind a neighbour that does.
- More than half of the groupings pay no solidarity grant and keep their whole loss: yes, 944 of 1 266.
- Fewer than fifty communes lose more than 2 % of their receipts: **no, 896**, among 7 270 that lose something. The hardest
  hit are villages: Hermin loses 24 %, Quiévelon 21 %, Rumont 20 %. The average says nothing of them.
- Both sides agree on the compensation within 1 % for nine communes in ten: **it cannot be read**. A grouping's accounts
  give what it pays in all, not to whom. By grouping, 984 of 1 108 agree, 89 %, so it does not hold there either.

Around Paris and Lyon the two sides now agree, on 3 372 and 213 million of compensation. The widest gap left is a grouping
that the map of communes has and the accounts of 2025 do not, for 30 million, against two groupings of Moselle at 15 each:
probably a merger after 2025, not checked.

Three limits. The map of who belongs to whom is today's, not that of 2025: 47 communes have no grouping in the accounts, and
lose nothing here. A grouping shares its cut in proportion to the solidarity grant each commune has, where a real one would
vote its own criteria. A commune's receipts and spending come from the ministry's individual accounts, which count
depreciation: the 2 844 communes that spend more than they receive before the cut are not those of the other levels.

## A level's file that says how to read its source

The local governments of the United States no longer have a reader written for them. Their `etage.toml` names
`packs/etages_par_fiche` as reader and says under `[lecture]` where the source is, whether it is of fixed width or CSV,
alone or in a zip, where each field sits, which group of lines to keep and what unit amounts are in; `[formules]` lists
the items that add up to receipts, spending and capital outlay; `[lecture.noms]` says where members' names come from.
Moving the five levels to it changed no figure: every member is the same to the cent as with the reader it replaces.
Special districts were then added with a file alone, `packs/us/etages/districts_speciaux`, and no line of code.

```
python -m packs.etages_par_fiche us/etages/districts_speciaux
```

The same reader then learned a chart of accounts. France's regions and departments say under `[plan]` which file
holds the chart's rules, which classes of accounts are flows, which are payments, which operations are capital and
what the rules call the party above; `membres_par_plan` adds accounts up from that. Every member is the same as with
the code it replaces, to a millionth of a euro. The French reader keeps two things only: fetching the accounts from
the ministry's site, which answers queries and gives no file, and the check against the totals of `packs/fr/local`.

What it does not do: the states' own table is a workbook laid out for reading, and the Union's members take figures
from their engines: those two keep readers of their own.

Four checks, written with the code before the first run. Three judge the calculation and pass: what is lost at the
top is what all levels bear in the end, 71.7 billion dollars; with shares at zero nothing comes down; nobody receives
less than nothing. The fourth says what the files could not link: five states have no school districts and two have
no counties, and they keep their share.

Limits: a proportion is taken over the levels the chain names, not over all a member hands; the states are read for 2023 and local governments for 2022; a member's parent is found by its name only; a
level bears from one level above in a chain, though its file may name several; nobody reacts otherwise.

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
