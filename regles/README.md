# regles

The law of each body, as data. The code in `modules/deliberation/` and `modules/demarches/` names no country and no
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

## droits

`roles` gives each role its `nom` and its `droits`: `lire`, `proposer`, `amender`, `debattre`, `participer`, `voter`, `presider`, `signer`,
`publier`, `archiver`, `organiser`. `fondateur` lists the roles of whoever creates the group. Someone can always organise: the last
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
the number of daily copies. `autorite` says who hears complaints in the country, and `base` why the body may keep these data.
