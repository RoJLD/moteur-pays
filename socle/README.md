# socle

The accounting base every country shares: sectors, flows, stocks, and the identities that must balance. Nothing here
names a country.

| File | Holds |
|---|---|
| `comptes.py` | sectors, flows, stocks, and the identities that must balance |
| `periode.py` | when something is in force, for institutions and rules alike |
| `institutions.py` | who exists, at which level, in charge of what, tied to whom, all dated |
| `nomenclature.py` | shared code lists, in `nomenclatures/`, and how a country's own list translates into them |
| `grand_livre.py` | who pays what to whom, one set of entries per publication |

## Describing institutions

One TOML file per country, `packs/<code>/institutions.toml`. Levels, kinds and powers are the country's own words:

```toml
[echelons.national]
nom = "National"
rang = 0                      # 0 is the widest

[natures.ministere]
nom = "Ministère"

[competences.ecole]           # `fonction` ties it to a COFOG code, `parent` makes it part of a wider power
nom = "École"

[acteurs.education]
nom = "Ministère de l'Éducation"
nature = "ministere"
echelon = "national"
debut = 1950-01-01            # `fin` is the first day it no longer exists
source = "Décret 1"

[[attributions]]
acteur = "education"
competence = "ecole"
role = "decide"               # or finance, execute, controle

[[relations]]
type = "fait_partie_de"       # or membre_de, tutelle, controle, nomme, elit, succede_a
de = "education"
vers = "gouvernement"
```

- `lire_institutions(pays, reforme)` reads several files; a later one changes only the fields it repeats. A reform is a file.
- `.au(jour)` keeps what is in force on a day.
- `.a_competence(acteur, competence, jour, role)` says whether an institution has a power that day.
- `.erreurs()` lists what cannot be true, `.lacunes()` what has no source or no start date yet.
- `[roles.x]` and `[types_relation.x]` add words the core does not have.
- Many alike, such as all municipalities, can be one entry with `nombre`. One of them, described apart, names it as its `modele` and
  shares its powers.
- Organs (a council, a mayor, a minister) are entries too, tied by `fait_partie_de`. They do not inherit the body's powers.
- Codes are unique within a country. Across countries, write `<country>/<code>`, such as `fr/communes`.
- Who pays whom is not described here but in the ledger of flows.

## Code lists

`commune("secteurs")`, `commune("fonctions")` and `commune("operations")` keep the sources' codes: national accounts sectors
and operations, and the OECD's codes for the functions of government (GF01, GF0101). A country's own list, such as budget
missions, is another TOML file, tied to a shared one by a correspondence. An amount whose code has no translation is
refused rather than lost.

## The ledger

An entry is a year, a payer, a receiver, an operation and an amount in millions, and may carry a programme of the country's own budget. A party is an institution's code or a
sector's. Three rules:

- **One set per publication.** The budget and the national accounts describe the same euros differently, so amounts are only
  added within one set (`Jeu`).
- **Transfers cancel out inside a group.** `.recettes({...}, annee)` and `.depenses({...}, annee)` keep what crosses its edge.
- **An unknown party stays unknown.** `S1N` means that the source gives the amount but not who is on the other side.

`packs/flux_publics.py` fills a first set for every OECD country: what each level of government receives and pays, and what
the levels pay each other. `raccords(code)` compares its totals with the published ones. Every level adds up everywhere, and
so do all of them together in France. Elsewhere the sum of the levels differs from government as a whole, and the gap is
computed, never hidden:

| 2024 | Gap in total spending | Why |
|---|---|---|
| France | 0 | |
| Japan | 0.8 % | even wages and taxes differ, so the levels and the whole probably do not cover the same twelve months; not confirmed |
| United States | 1.0 % | capital transfers from the federal government to the states, whose receiver is not published |
| South Korea | 24 % | no transfer between levels is published with its receiver, so they are counted twice |
