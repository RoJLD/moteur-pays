# moteur-pays

A country engine: a generic model of how a country works, its economy, its public money and its administration.
France is the first case, never a special case written into the core. The United States, South Korea, Japan, Germany and
Italy followed.

## Status

Opened on 2026-12-26. The first prototype answers one question: who lends to whom in France, and what becomes of the
public debt if rates, growth or the primary balance change. It gives orders of magnitude for debate, not an official
costing, and says « maquette non validée » until its four checks all pass. Only France and Italy pass them so far: their published
figures are found again and the outside orders of magnitude are met, which does not make a projection a forecast.

```
python lancer.py scenarios/hausse-des-taux.toml   # run a scenario from its parameter file
python lancer.py controles                        # the four checks
python lancer.py recul                            # how far past debts strayed from their deficits, for every country
python lancer.py ecarts                           # what separates each country's debt from the IMF's: start, growth, deficit, the rest
python lancer.py atlas                            # build the atlas: institutions, and who pays what to whom, in sorties/atlas.html
python lancer.py carte                            # build the map of money flows: all that enters France and leaves it, then what households and companies earn and pay, then who sells to whom among 37 branches of activity, then what banks, insurers, funds and government own and owe and why the public debt moved, then each French tax, who receives it, what it pays for, then one service at a time (ministries as spent in 2025, hospitals, every local authority and its satellites), how much of it is published, estimated or unknown, what tax breaks, grants to associations and fraud amount to, where two sources disagree, and what changes if a tax changes, in sorties/carte.html
python lancer.py ecran                            # build the screens in sorties/: index.html, every country; plans.html, recovery plans; simulateur.html, a reform for France
python lancer.py pays                             # the same calculations for every country, side by side
python lancer.py plans                            # recovery plans for France, under seven schools of thought
python lancer.py evaluation                       # what a reform promised, against what was observed since
python lancer.py transparence                     # declared interests, meetings and lobbying, cross-checked, on an invented example
python lancer.py regalien                         # defence, police, rescue, justice, prisons, diplomacy, asylum: who pays, and what a target costs
python lancer.py etat                             # what running the State takes: staff, buildings, IT projects, office tools (France)
python lancer.py achats                           # purchases, contracts and grants, from the need to the payment, on an invented town
python lancer.py modeles                          # the same shocks as Mésange and ThreeME
python lancer.py controles us                     # add a country code to any of the above (fr, de, it, us, jp, kr, br)
python lancer.py pays parametres/base-commune.toml  # same, with a settings file: one definition of debt for all
python lancer.py pays parametres/base-maastricht.toml  # the same, in the Maastricht definition
python lancer.py branches                         # who depends on whom, in 38 branches (France, Germany, Italy, United States)
python lancer.py circuit                          # what a measure does once households and firms react (France)
python lancer.py menages tva=-0.5 prestations:modestes=0.5  # who gains, who loses, among 40 kinds of households (France)
python lancer.py reforme                          # one file per reform: cost, winners and losers, activity, debt (France)
python -m packs.us.extraire                       # refresh a country's data (fr, de, it, us, jp, kr, br)
python -m packs.rafraichir                        # refresh every source, and report what it changes in the results
python -m packs.fr.budget_etat extraire           # refresh France's State budget; without `extraire`, rebuild from what is frozen
python -m packs.fr.local extraire                 # the same for the accounts of local authorities
python -m packs.fr.local commune <SIRET> <code>   # describe one city as a pack of its own, as for Angers
python -m packs.fr.annuaire                       # directorates and independent authorities, from the public directory
python -m modules.deliberation.exemple            # an invented reform, amended, voted and published
python -m app essai                               # the debate and voting app, with an invented group
python -m app essai institution                   # compose an institution on forms, then try it
python -m app                                     # the same app for your own group, kept in donnees/groupe.db
python lancer.py cas-types                        # French taxes and benefits applied to typical households, before and after a reform
python lancer.py droit                            # what a request for a benefit entitles to, and why (France)
python lancer.py urbanisme tests/urbanisme/maison.toml  # may this house be built, what to ask for, and the tax due
python lancer.py services                         # who pays for water, waste and transport around Angers, and what a price rise brings
python -m modules.echanges.exemple                # one institution uses what another knows, and the person sees it
python -m modules.federation.exemple              # two institutions on two servers, with no central base
python -m modules.entreprises.exemple             # an invented restaurant: opening, trademark, inspection, budget
python -m modules.agriculture.exemple             # an invented farm: request, advance, check, balance
python -m modules.energie.exemple                 # an invented household: energy voucher, bill, unpaid bill
python -m modules.vie_civile.exemple              # invented people: a birth, a move, a passport, a town election
python -m modules.ecole.exemple                   # invented pupils: grant, exam, places in the next school
python -m modules.sante.exemple                   # an invented patient: care given back, sick pay, health record
python -m modules.versements.exemple              # an invented parent is paid each month, then gives back an overpayment
python -m modules.registres.exemple               # an invented association's registers: a move, a correction, an erasure
python lancer.py cout                             # what new rules cost, checked against official costings
python lancer.py pauvrete                         # who is poor, and what new rules do to poverty and inequality
python lancer.py dsge                             # the same measures when households and firms look ahead
python lancer.py generations                      # pensions, care and debt until 2070, and which generation pays
python lancer.py organisations                    # who belongs, pays and decides in the UN, IMF, EU, NATO and WTO
python lancer.py traites                          # who promised what in seven texts, and who keeps it
python lancer.py aide_commerce                    # development aid; embargoes, tariffs and trade agreements
python lancer.py faillites                        # which shock makes firms fail, and how far it travels (France)
python lancer.py comptes                          # the budget and the books of a small institution: two invented examples
python lancer.py association                      # an invented association over a year: members, fees, general meeting, accounts
python lancer.py cooperative                      # an invented cooperative shop over a year: shares, sales, surplus shared out by purchases
python lancer.py institution                      # an invented café run by an association, made only from a file that names its pieces
python lancer.py agents                           # payslips, leave, goods and letters of two invented employers (France, 2026)
python lancer.py commune                          # an invented municipality: council, budget, civil registers, canteen (France, 2026)
python lancer.py continuite                       # an invented municipality under a cyberattack: its box, work on paper, back to normal
python lancer.py collectivites                    # three invented communes, their grouping, and the prefecture that reads their acts (France, 2026)
python lancer.py dotations                        # who gains and who loses, commune by commune, when the State's grants move (France)
python lancer.py dotations formule                # the same grants computed by the law's own formula, commune by commune (France, 2025)
python lancer.py fiscalite                        # declare, pay, correct and contest a tax; bring goods in (France)
python lancer.py monde                            # countries linked by trade; add `controles` for its six checks
python lancer.py equilibre carbone=100            # which branches grow or shrink once prices have moved
python lancer.py territoires carbone=100 rendu    # which French departments win or lose, in money and jobs
python lancer.py prospective                      # France in 2070 under several climates, populations and productivities
python lancer.py liens                            # what is not linked yet: engines, pages, institutions, countries; add a family or `tout`
python lancer.py assistant chercher pension       # search the public data; with an AI, ask it a question or have it draft a text
python -m pytest                                  # tests (pytest needed, nothing else)
```

Running it needs Python 3.11 or later and no package, except to ask Claude: `pip install anthropic`.

## Layout

One folder per kind of object, as if a kit already existed, so that one can be drawn from it later. It is a proposal,
easy to change; no generator is built.

| Folder | Holds |
|---|---|
| `socle/` | the accounting base every country shares |
| `packs/` | one folder per country: data extracts, calibration, published figures; how to add one is in its README |
| `modules/` | the models that plug into the base |
| `hypotheses/` | named sets of assumptions, with sources and ranges |
| `regles/` | the law of each body: how it votes, meets, publishes, takes part, keeps documents and registers, and answers requests |
| `parametres/` | settings: how debt is defined, and any country assumption to replace |
| `plans/` | recovery plans: several measures with their calendar |
| `reformes/` | reforms: the format of a plan, plus who gets or pays |
| `traites/` | treaties and pledges: who is bound, since when, and to what |
| `scenarios/` | one parameter file per trial |
| `attentes/` | what we expected of the public accounts, frozen before they come out and never changed |
| `ecran/` | the prototype's screens |
| `app/` | the app where a group proposes, consults, debates, votes, publishes, answers requests and keeps its documents, registers and books, buys, grants, collects taxes, pays staff, calculates from the published rules, asks an AI, or runs an association or a town hall; how it protects its members is in its README |

## What is settled

- **Generic core, countries as data.** What is true of France only lives in France's case.
- **Data keeps its own licence.** `DONNEES.md` lists each source and its terms, apart from the code's.

## Not decided

The modelling method and the final name.

## License

[PolyForm Noncommercial 1.0.0](LICENSE.md): you may use, change and share this code for any noncommercial purpose.

To use it in a paid product or service, or to sell it, ask for a commercial license first: open an issue in this
repository.

This covers the code. The data in `packs/` keeps its publishers' terms, listed in [DONNEES.md](DONNEES.md).
