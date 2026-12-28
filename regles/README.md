# regles

The law of each body, as data. The code in `modules/deliberation/`, `modules/demarches/` and `modules/registres/` names no country and no
threshold: a new body is a new file here. Files starting with `exemple-` are not anybody's law, only a starting point.

Every file has `nom` and `source`. A share is written as a fraction in quotes, `"3/5"`, because a decimal is not exact. An
unknown field is refused, so a misspelt rule is never ignored.

## votes

| `methode` | Fields |
|---|---|
| `majorite` | `conditions`, all of them required: `part`, `base`, `strict` (more than, or at least), `poids`, `minorite_de_blocage`. Then `voix_preponderante`, `participation`, `participation_stricte` |
| `election` | `tours`, a list of `absolue` or `relative`; `departage` |
| `classement` | `calcul`: `alternatif`, `condorcet` or `borda`; `departage` |
| `consensus` | `objections_admises`, `objection_motivee`, `accords`, `tours`, `repli` (the vote held if it fails) |

`base` is what the share is taken of: `exprimes` (for and against), `votants` (abstentions too), `presents` or `membres`.
`departage` lists what settles a tie, in order: `premiers_choix`, `ordre` (an order set beforehand, such as age) or
`tirage` (a draw from a public seed, that anyone can redo). A tie the rule does not settle is reported as one.

These sources were read in official summaries, not all in the statute itself: have them checked before relying on them.

## dotations

How a State shares its grants among its communes in one year: the envelopes, the weights, floors and ceilings, who may
enter, and the values of a point its notes publish, kept only to compare. `calcul` names the pack that applies them. Read
by `modules/dotations/formule.py`.

## groupements, legalite

Read by `modules/collectivites`. A grouping's file gives the table of seats, the cap, the seats added when many communes had
none, then for each consultation its time to answer, what silence means (`favorable` or `sans_avis`), the pairs of thresholds
(`communes`, `habitants`, `plus_que` for more than the share) and whether an order of the State is needed. A `legalite` file
gives the types of act to send, the time to go to court and to answer, and what makes a budget late or a deficit large.

## assemblees

| Field | What it sets |
|---|---|
| `convocation`, `urgence` | notice, as `{ jours = 3, franc = true }`; without `urgence`, no short notice is possible |
| `urgence_ratifiee` | the sitting must accept the urgency before anything else |
| `quorum`, `quorum_strict`, `quorum_representes` | share of the members, more than or at least, proxies counted or not |
| `seconde_convocation` | days after which a new sitting needs no quorum |
| `pouvoirs` | proxies one member may hold |
| `hors_ordre_du_jour` | whether an item can be added during the sitting |

## actes

| Field | What it sets |
|---|---|
| `types` | kinds of act, and the letters of their numbers |
| `formalites` | what must be done before an act binds; `publication` always is |
| `entree_en_vigueur` | time between the last formality and the first day in force |
| `recours` | time to contest the act, after the last formality |

A time limit is `{ jours = 8 }` or `{ mois = 2 }`. `franc` leaves out the last day as well as the first, and `report` moves an
end on a closed day to the next open one. Holidays are given by the caller, since they belong to a country.

## demarches

| Field | What it sets |
|---|---|
| `delai`, `silence` | time to answer, and what no answer means: `acceptation`, `rejet` or `aucun` |
| `incomplet` | a request for documents makes the time start again on their arrival (`repart`), or suspends it (`suspend`) |
| `champs`, `pieces`, `etapes` | the form, the documents, and what must be done before deciding |
| `recours` | appeals: `delai`, `reponse` (then silence rejects), `apres` (one that must come first), `proroge` (one whose time starts again) |
| `recours_sans_mention` | time to appeal when the notice did not say how; left out, there is no limit |

The French files hold the general rule. Many procedures have their own time limits: planning permission, for one, no longer
extends the time to go to court after an informal appeal since the law of 26 November 2025.

A field of type `liste` holds lines, each with its own `champs`. `format` and `attendu` (the same in words), `minimum`, `cle`
(check digits: `luhn`) refuse a wrong value; `raison` says why it is asked.

`droit` ties the form to dated rules (see `modules/README.md`):

| Field | What it sets |
|---|---|
| `regles`, `lu_le` | rule files, from the root of the repository, and the day they were last checked against the law |
| `resultat`, `unite` | the rule that gives the amount |
| `donnees`, `membres`, `donnees_membres` | which field gives which data, for the household and for each line of the list; a date gives an age, or `{ champ, en }` with `age_en_mois` or `aaaamm` |
| `au` | the date field whose day decides the law and the ages, for a right that starts later than the request |
| `rang` | the data that receives the rank of the month paid, for an amount that changes with time |
| `conditions` | rules that must hold, or nothing is due |
| `coherence` | rules that must hold, or the answers contradict each other and the form is refused |
| `a_verifier` | what no rule covers, left to a person |

`demarches/droits/fr-conditions.toml` adds the conditions of RSA and prime d'activité that `packs/fr/regles/` leaves out: age,
studies, residence. They were read on service-public.gouv.fr, not in the law, and no lawyer has checked them. That silence means
refusal after two months is the general rule, not one found for these two benefits.

## versements

One file per benefit: how a granted request is paid. The sources and what they leave out are in each `source`.

| Field | What it sets |
|---|---|
| `demarche`, `payeur`, `operation`, `programme` | the procedure, the institution that pays, and where it lands in the ledger and its budget |
| `debut` | first month paid: `mois de la demande`, `mois suivant` or `date demandée` |
| `jour`, `decalage` | day of payment, and months after the month due (1) |
| `declaration` | months an answer holds; left out, it holds until it changes |
| `duree` | the rule that gives the number of days paid, 30 a month |
| `retenue` | a `droit` that gives the most to hold back each month; left out, only what is agreed |
| `avant_retenue`, `prescription`, `suspensif` | time before the first deduction, how far back a month is corrected, whether contesting stops the deductions |

## impots

One file per tax. `procedures/` holds what the taxes of a country share: interest by the month, surcharges, time to answer, to claim
and to recover. `controles/` holds criteria to choose returns to check; the only one is invented. A due day is `{ mois = 1, jour = 24 }`:
the 24th of the first month after the period.

| Field | What it sets |
|---|---|
| `periode`, `declaration`, `paiement` | `annee`, `mois` or `trimestre`, and the last days to declare and to pay |
| `etabli` | `spontane`: paid with the return. `avis`: paid `delai_avis` after a notice, never late before `pas_avant` |
| `calcul`, `loi` | a `droit` (see demarches) that gives the tax, under the law of the end of the period (`fin`) or of the last day to declare (`declaration`) |
| `credit`, `credit_min` | the rule that gives what is owed back, and the smallest refund |
| `interets`, `par_exercice` | from when a correction bears interest |
| `assiette`, `tolerance` | a good-faith mistake up to that share of the base bears none |
| `majoration_paiement`, `mise_en_demeure`, `remise` | surcharge for late payment; whether a formal notice comes before the tax is set without a return; whether the tax itself can be waived |

## douane

`forfaits` are amounts per category of goods, each with its dates and its ceiling; `droit = true` when it replaces the tariff.
`positions` is an extract of the tariff. `part_union` is the share of duties that a customs union receives.

## registres

| Field | What it sets |
|---|---|
| `registres.<code>` | `nom`, `champs`; `uniques` (no two records share it); `ressemblance` (all alike, probably the same) |
| `personnel`, `conservation` | about people: every field needs a `raison`, and a closed record has a time after which it is erased |
| `liens.<code>` | `nom`, `de`, `vers`, `champs`; `un_seul` for one at a time |

## echanges

| Field | What it sets |
|---|---|
| `conservation`, `alerte_par_jour` | how long a line of the access log is kept; readings a day by one person from which someone looks into it |
| `lectures.<code>` | one kind of reading: `nom`, `finalite`, `base` (the law), `detenteur`, `demandeur`, `registre`, `champs` (`<link>.<field>` for a linked record) |
| `identite` | field of the register to field of the form: what finds the person |
| `procedures`, `droit` | procedures of which one must be open; what the reader's role must allow |
| `reponse`, `age_minimum` | `oui ou non` instead of the values, about an age or about values given to be checked |
| `formulaire` | field of the form to field read, to fill the form in for the person |
| `urgence`, `differe` | may be read without a request in an emergency; how long before the person sees it, for an inspection |

## federation

| Field | What it sets |
|---|---|
| `accord` | more than this share of the other members must sign to let one in or out, or to replace a lost key |
| `validite`, `taille_max` | seconds during which a message can be used, and its size in bytes |

## entreprises

| File | What it sets |
|---|---|
| `fr-ouvrir` | `questions`, then `formalites`: `quand` (answers that call for it), `avant` (days before opening) or `apres`, `duree`, `demande` (what comes first), `valide`, `cout`; `refus` (what is forbidden); `non_couvert` |
| `fr-inspection-du-travail` | `manquements`, `plafond` for each worker, `observations`, `prescription`, what raises the ceiling, `creance` |
| `fr-concentrations` | `seuils` with their dates, `phases` in working days |
| `fr-propriete-industrielle` | `types.<code>`: `duree`, `depot`, `unite_en_plus`, `examen`, `annuites`, `opposition`, `renouvellement`, each price `normal` and `reduit` |

`creance` says who is owed (`crediteur`), by whom (`debiteur`), the `operation`, the time to pay and to contest, and whether
contesting stops the time to pay.

## agriculture and energie

| File | What it sets |
|---|---|
| `agriculture/fr-pac-2026` | a campaign: `ouverture`, `limite`, `cloture`, `retard_par_jour`, `feries`, `versements` (each with its `part` of what is due, earlier ones included), who pays whom |
| `energie/fr-cheque` | `bascule` and `fin`: when a voucher runs out |
| `energie/fr-tarif-reglemente` | `grilles` with their day: yearly and kWh price by power, `accise`, `tva` |
| `energie/fr-impaye` | `attente`, `premier`, `second` (time left by each letter), winter truce, what is allowed during it |

## vie_civile, ecole and sante

| File | What it sets |
|---|---|
| `vie_civile/fr-naissance`, `fr-demenagement`, `fr-deces` | `questions` and `formalites`, as for `entreprises/fr-ouvrir`; a formality without `avant` or `apres` has no deadline known |
| `vie_civile/fr-titres` | `types.<code>.tranches`: from which `age`, `prix`, `perte` (price once lost), `validite` |
| `vie_civile/fr-elections-municipales` | `inscription` (the nth such weekday before the vote), `derogation`, `procurations`, `reponse_radiation`, `prime`, the two thresholds |
| `ecole/fr-bourse` | `versements` (month, day), `absences` and `retenue_par_jour`, `programmes` by kind of school |
| `ecole/fr-brevet` | `controle` (weight of the year), `epreuves` and their weights, `admis`, `mentions` |
| `ecole/exemple-affectation` | `criteres` and their points |
| `sante/fr-remboursement` | `actes`: `taux`, `hors_parcours`, `retenue`; `retenues`: `montant`, `par_jour`, `par_an` with its days, `groupe` |
| `sante/fr-arret` | `carence`, `versement`, longest prescriptions, longest stop |
| `sante/exemple-dossier-de-sante` | `types` of documents, `professions` and the types each may read, `conservation` of the access log |

## evaluation

| Field | What it sets |
|---|---|
| `tolerance` | share of the way that may be missing from a promise still said to be kept |
| `partielle` | share of the way from which it is kept in part |
| `rendez_vous` | the reports due, each with its `delai` from the day the reform came into force |

## transparence

| Field | What it sets |
|---|---|
| `depot`, `modification`, `fin_de_fonctions` | time to declare one's interests, on arrival, after a change, on leaving |
| `interets_passes_mois`, `apres_fonctions_mois` | how long a past interest counts, and how long a new job must be cleared first |
| `cadeau_seuil`, `cadeau` | value from which a gift is declared, and the time to do it |
| `masquer` | fields of an interest never made public |
| `publication_rencontre`, `inscription_requise` | time to publish a meeting; whether the visitor must be on the register |
| `seuil_actions`, `seuil_mois`, `inscription` | contacts that make registration compulsory, over how many months, and the time to register |
| `bilan_mois`, `bilan` | period each report covers, and the time to file it |

A rule we did not find is left out, not assumed: the head of each file says what is missing.

## achats

| Field | What it sets |
|---|---|
| `paliers` | the procedure from each amount before tax, by `categories`, `acheteurs` and dates (`debut`, `fin` left out) |
| `procedures` | `concurrence`, `publicite` (`"a ou b"` for a choice), `reception` (least time to answer), `attente` (before signing), `offres` |
| `petits_lots` | lots treated on their own amount: `plafonds` of each, `part` of the whole for all |
| `dispenses`, `modifications` | reasons to skip competition; grounds to change a contract, with their limit |
| `paiement` | `delai`, `forfait` and `marge` for a late payment, `references` (rates by date), `fin` (after which no rate is known) |
| `publication`, `avance`, `avance_mois` | amount from which a contract is public; when an advance is owed |

France's file needs the central bank rate of each half-year: without it, late interest is reported as unknown.

## subventions

`versement` (time to pay), `convention` (amount above which an agreement comes first), `compte_rendu` (time to account for it),
`comptes_certifies` (yearly total that calls for an audit), `part_max` (of the project's cost).

## droits

`roles` gives each role its `nom` and its `droits`: `lire`, `proposer`, `amender`, `debattre`, `participer`, `voter`, `presider`, `signer`,
`publier`, `archiver`, `correspondre`, `tenir` (registers), `instruire` (requests), `budgeter`, `engager`, `ordonner`, `payer`, `ecrire`, `cloturer` (books), `organiser`. `fondateur` lists the roles of whoever creates the group. Someone can always organise: the last
mandate that allows it cannot be ended. `delegables` lists the rights a holder may lend, never `voter` nor `organiser`, and
`delegation_max` how long at most.

## participation

`[petition]`: `seuil` is the share of those who may sign, with a `minimum`; signatures are collected for `duree`, and the body
answers within `reponse` once the threshold is reached. `[consultation]`: under `reponses_min` answers, nothing is published.
`[budget]`: `methode` is `majoritaire` (most approved projects first) or `parts_egales` (method of equal shares: the budget is
split between voters, so that a majority cannot take all of it).

## conservation

`[series.<code>]` is one kind of document: `nom`, `source`, `depart` (the event that starts the time), `duree` (none: kept for
ever), `sort` once it is over (`conserver`, `eliminer`, `trier`), and `reserve = true` when only those with the right `archiver` may
read it.

## vie_privee

`journal_acces` and `courrier` are the time each line of the access log, and each ended exchange of letters, is kept. `sauvegardes` is
the number of daily copies. `demandes` is the time a request is kept once answered; without it, requests stay. `autorite` says who hears complaints in the country, and `base` why the body may keep these data.

## assistants

`exterieur` and `local` list what an AI may read, among `public`, `groupe`, `etat` and `personnel`, when a service outside runs it or
when the institution does; `exterieur` can only hold `public`. `adresses` names the institution's own machines, and `tours` is the
number of searches and calculations before the AI must answer.

## associations

Statutes, tied to the files above by name: `registres`, `comptabilite` (in `modules/comptabilite/regles/`), `assemblee`, and `votes`,
one for each kind of decision: `ordinaire`, `election`, and others such as `statuts`. All are majority rules but `election`.

| Field | What it sets |
|---|---|
| `comptes` | accounts that receive `cotisations` and `dons`, and the result: `excedent`, `deficit` |
| `fiches` | what the registers call `personnes`, `organisations`, `lien` (membership) and `naissance`, when they use other words |
| `periode`, `echeance`, `tolerance`, `relances` | what a fee covers, time to pay, how long one still votes after it, days of the reminders |
| `appel_comptabilise` | whether a fee counts as income when called (`true`) or when paid |
| `mandat`, `cumul` | length of a term, and whether one person may hold several offices |
| `assemblee_annuelle`, `declaration_dirigeants` | last day to approve the accounts, and to declare new officers |
| `recus` | `habilitee`: may issue receipts for gifts; `cotisations`: fees count in them |
| `vote` | `a_jour`, `anciennete`, `age_min` |
| `tarifs.<code>` | `montant`, `age_min`, `age_max`, `organisation`, `libre` (the member may give more) |
| `fonctions.<code>` | `minimum` and `nombre` of holders, `gestes` they may do |

## cooperatives

Statutes. Every field that `associations` shares works the same: `registres`, `comptabilite`, `assemblee`, `votes`, `mandat`, `cumul`,
`assemblee_annuelle`, `declaration_dirigeants`, `fiches`, `vote`, `fonctions`.

| Field | What it sets |
|---|---|
| `comptes` | accounts for `capital`, `banque`, `ventes`, the reserves `legale` and `statutaire`, `dus` (owed to members) and `deficit` |
| `parts` | `valeur` of a share, `minimum` to hold for a person and `minimum_organisation`, `plancher`: least share of the highest capital |
| `partage` | `reserve`: least share of a surplus kept until reserves reach the capital; `interet_max`, yearly; `pertes_sur_reserves` |
| `clients.part_max` | most of the sales that may go to people who are not members |
| `revision` | time between two cooperative reviews |

## institutions

Statutes for the factory (`modules/institution/fabrique.py`). `pieces` lists what the institution is made of, and each piece asks for its
own fields, described above. A field without its piece is refused.

| Piece | `comptes` | Other fields |
|---|---|---|
| always | `deficit` | those that `cooperatives` shares with `associations` |
| `cotisations` | `cotisations` | `tarifs`, `periode`, `echeance`, `tolerance`, `relances`, `appel_comptabilise` |
| `dons` | `dons` | `recus` |
| `parts` | `capital`, `banque` | `parts` |
| `ventes` | `ventes` | `clients` |
| `report` | `excedent` | |
| `partage`, with `parts` and `ventes` | `legale`, `statutaire`, `dus` | `partage` |
| `formalites` | | `formalites`: `actes` (a file of `actes/`), `type` of act taken by the meeting, `signataire` (the office that signs) |

Give either `report` or `partage`. Without `formalites`, a vote takes effect at once.

## communes

One kind of municipality, tied by name to the files above: `assemblee`, `votes` (`ordinaire`, `election`), `actes`, `comptabilite`,
`etat_civil`, `services`, `paie`, `patrimoine`.

| Field | What it sets |
|---|---|
| `sieges`, `adjoints` | seats of the council, and the largest share of them that may be deputies |
| `reunion` | the longest time between two sittings |
| `retrait_comptes` | whether the mayor stays out of the vote on the accounts |
| `affectation`, `subventions` | accounts that receive the result (`reserve`, `excedent`, `deficit`), and the one grants are paid from |
| `types` | which type of act is a `deliberation`, an `arrete`, a `decision` |
| `fonctions.<code>` | `gestes` it may do; `elue = true` when it comes from an election. `maire` and `adjoint` name two of them |
| `delegations.<code>` | what the council may let the mayor decide; `plafonne = true` when it must set an amount |
| `reponse`, `conservation_courrier` | time to answer a letter, and to keep it |

## etat_civil

`registres.<code>`: `lettre` (starts the numbers), `champs`, `evenement` (the field that holds the day), `delai` to declare it (after,
a judgment is needed), `extrait` (fields anyone may be told), `ouvert = true` when anyone may have a full copy, `communicable` (years
after which anyone may). `proches` lists who may have a full copy at any time.

## quotidien

Everyday services of a municipality.

`services.<code>`: `unite`, `compte`, `tarif` as `[income index from which it applies, price]`, `places`, `jours` open (Monday is 0),
`reservable = true` for a place one books. `facture_minimum`: less waits for the next bill. `revision`: when incomes are asked again.
`conservation`: how long a family's file is kept once it uses nothing.

## continuite

| Field | What it sets |
|---|---|
| `fraicheur`, `essai` | how old a box may be, and the time between two trials of starting again from one |
| `appuis.<code>` | whom to call; `telephone` only for a public number, the others are given when the box is made |
| `gestes` | what to do first, in order; `heures` from the moment the attack is noticed, `appui` whom to call for it |
| `services` | how long each can stop (`heures`), how it goes on (`papier`), sheets printed for it (`feuilles`), slips it writes (`genres`) |
| `attente` | account for wages paid in excess, until they are taken back |

## paie

What makes a payslip. The figures themselves are dated rules (`legislation`), shared with the rest of the engine: a rate is written once.

| Field | What it sets |
|---|---|
| `valable` | first and last day the rates were read for: outside, no payslip |
| `gains.<code>` | what is paid: `montant` (a rule or a piece of data), `compte`; `soumis = false` for a refund of costs |
| `lignes` | each contribution: `base` with the rates `agent` and `employeur`, or `montant_agent` and `montant_employeur`; `si`, `deductible`, `employeur_imposable` |
| `organismes.<code>` | who receives them: `compte`, and `jour` of the next month |
| `impot` | the default scale, used when no personal rate is given |
| `annuelles` | taxes on the payroll of the year |
| `prorata` | an incomplete month: `trentieme` or `ouvres` (days worked) |
| `minimum`, `conditions` | the least wage, and the cases this file does not cover, which are refused |
| `postes` | whether the assembly must create a post before anyone is hired |
| `conges` | `par_mois` or `semaines`, the start of the year of leave, `jours` (`ouvres`, `ouvrables`), `arrondi`, `report` |
| `conservation` | how long a file is kept after the contract ends |

## patrimoine

`categories.<code>` gives the account of a kind of good, the account and the years over which it loses value, and its `controles`, each
with `tous`. `dotation` and `sortie` are expense accounts; without `sortie`, a sale is refused. `chapitres` is for budgets that vote these
entries.

## urbanisme

- A country's file (`fr.toml`): `regles`, dated rules that must define `formalite`, `delai_instruction`, `architecte` and
  `versements_taxe`; `demarches`, the request for each level of `formalite`; `beneficiaires`, who receives each share of the tax.
- A plan: `usages`, `zones`, and `servitudes` laid over them. Each area has `contours`, `interdits` (uses) and `regles`; a rule has
  `mesure`, `max` or `min`, `par` (for each home, say), `usages` it is limited to, and `debut` and `fin`. An area may be
  `urbaine`, `protege`, need an `accord`, or have `silence_refus`.
- A cadastre: `parcelles`, each with its `contour` in metres, and its `detenteurs` as codes with shares.

## services

| Field | What it sets |
|---|---|
| `regles`, `parts` | dated rules that price the service; each part names its rule, who receives it (`vers`) and its `operation` |
| `quantite`, `duree`, `unite` | the data that hold what was used and the share of a year billed |
| `paiement`, `relances` | time to pay, then each reminder with its own time; `apres_aide` waits for the answer to a request for help |
| `fuite` | beyond `facteur` times the usual use of the last `annees`, the excess is given back if a repair is proved within `attestation` |
| `aide`, `coupure_interdite` | how long a request for help holds reminders back; whether a main home can be cut off |

## etat

`avis` lists the purchases to show before they start: `objet`, `debut` (the day the rule applies), `seuil` in millions, `jours` to
answer, and `silence`, `acceptation` or `rejet`. The latest rule in force on the day wins. `bureaux` gives `cible` and `plafond`, in usable
square metres for each person.
