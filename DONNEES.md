# Data: sources and terms

The figures in `packs/` are public statistics, not the author's work. They keep their publishers' terms, whatever the licence of
the code. Each `extraits/manifeste.json` gives the source, licence, address, date and digest of every extract beside it.

| Publisher | Where | Terms |
|---|---|---|
| OECD | `ocde/`, `structure/`, `flux/`, `branches/`, `menages/`, `regalien/`, and the extracts of `us`, `jp`, `kr` | CC BY 4.0, source to cite: https://www.oecd.org/en/about/terms-conditions.html |
| OECD | `packs/monde/extraits/`: trade between countries and with the euro area as a whole (TiVA, 2026 edition), and each country's exports, imports and GDP | CC BY 4.0, source to cite: https://www.oecd.org/en/about/terms-conditions.html |
| ECB, with Insee, Banque de France, Destatis, Bundesbank, Istat, Banca d'Italia | `extraits/` of `fr`, `de`, `it` | free reuse, source quoted, statistics not modified: https://www.ecb.europa.eu/stats/ecb_statistics/governance_and_quality_framework/html/usage_policy.en.html |
| Insee (quarterly public debt, balance and interest, from its macroeconomic data bank) | `packs/fr/insee/` | Licence Ouverte 2.0: https://www.insee.fr/fr/information/2008466 |
| Eurostat and Insee (consumer prices, France and euro area), read at the ECB | `packs/fr/prix/` | free reuse, source quoted, statistics not modified: same page of the ECB as above |
| DGFiP (the State's monthly budget), read at Insee for the totals and at data.economie.gouv.fr for the detail | `packs/fr/budget_mensuel/` | Licence Ouverte 2.0 for both |
| Banque de France, read at the ECB (financial assets and debts by sector, table QSA); OECD (what government owns besides, and the financial assets and debts of its three tiers) | `packs/fr/finance/` | as for the ECB and the OECD in this table |
| Banque de France and Caisse des dépôts (what they pay the State for 2025), copied from their published results | `packs/fr/finance/versements_2025.csv` | figures quoted with their source |
| Banque de France, read at the ECB (balance of payments and external position, table BPS); OECD (goods by product and partner, services by partner, direct investment by country); IMF (survey of portfolio investment, read on DBnomics) | `packs/fr/exterieur/` | as for the ECB, the OECD and the IMF in this table |
| IMF | `fmi.csv`, all of `packs/br/`; the Government Finance Statistics are read on DBnomics, which republishes them unchanged | reuse with attribution; commercial reuse needs the IMF's permission: https://www.imf.org/en/about/copyright-and-terms |
| IMF | `packs/monde/extraits/creances.csv` and `changes.csv`: public debt securities of one country held by another's residents (CPIS), and end-of-year exchange rates (IFS), both read on DBnomics, which republishes them unchanged | reuse with attribution; commercial reuse needs the IMF's permission: https://www.imf.org/en/about/copyright-and-terms |
| Our World in Data, after the Global Carbon Project | `packs/monde/extraits/emissions.csv`: CO2 emitted a year by each country and the world; `packs/monde/biens_communs.toml` quotes the carbon budgets left from the Global Carbon Project's page | CC BY 4.0, source and authors to credit: https://creativecommons.org/licenses/by/4.0/ |
| European Commission, "EU spending and revenue 2000-2025", read in the public copy `datasets/eu-budget-by-country` on GitHub | `packs/monde/extraits/budget_union.csv`: what the Union spends in each member State a year, its recovery plan apart, and the State's national income | CC BY 4.0 as the copy states; the workbook's own licence could not be opened from here |
| Tesouro Nacional, Banco Central do Brasil | `packs/br/*.toml` | a few figures quoted, each with its address |
| South Korean government (accounts of 2025, plan for 2026 to 2030), read in the press and at a research institute | `packs/kr/plan_budgetaire.toml` | a few figures retyped, each table with its address |
| Eurostat, read on DBnomics, which republishes it unchanged | `packs/de/branches/extraits/symetrique.csv` | reuse with source quoted: https://ec.europa.eu/eurostat/help/copyright-notice |
| BEA and US Treasury | `packs/us/extraits/` | public domain |
| OECD (Revenue Statistics: each French tax and who receives it; spending of each level of government by function) | `packs/fr/argent_public/extraits/recettes.csv`, `fonctions.csv`; the names in `taxes.toml` are ours | CC BY 4.0, source to cite: https://www.oecd.org/en/about/terms-conditions.html |
| French finance ministry (accounts of each commune and grouping, 2025; budgets of the State's operators, 2026) | `packs/fr/un_service/extraits/communes.csv`, `groupements.csv`, `operateurs.csv`; the names of the lines in `services.toml` are ours | Licence Ouverte 2.0 |
| Anap (Hospi Diag: accounts of each hospital, 2015, the last year published) | `packs/fr/un_service/extraits/hopitaux.csv` | Licence Ouverte |
| Drees (all public hospitals together, 2024) | seven rounded amounts in `packs/fr/un_service/services.toml`, read in the published table | source quoted |
| French budget department (earmarked taxes, 2024 bill) | `packs/fr/argent_public/extraits/affectees.csv` | Licence Ouverte 2.0 |
| French ministries, public directory | `packs/fr/budget/`, `local/`, `dotations/`, `etages/`, `communes/`, `services/`, `annuaire/` | Licence Ouverte 2.0 |
| Interior ministry (DGCL), criteria and amounts of the grants to communes, read at the observatory of local finance (data.ofgl.fr); Insee, list of merged communes | `packs/fr/dotations/formule/` | no licence stated for the first: public information of the State, reused with its source and date; Licence Ouverte 2.0 for Insee |
| Interior ministry (DGCL), technical notes of 2025, read on the site of the prefecture of the Loire | `regles/dotations/` | rates retyped, address in the file |
| geo.api.gouv.fr (which grouping each commune belongs to) | `packs/fr/etages/communes_une_a_une/` | Licence Ouverte 2.0 |
| U.S. Census Bureau (state government finances, public-use files by item code), Bureau of Economic Analysis (GDP by state) | `packs/us/etages/` | US federal government works; the Census table asks to cite the Census Bureau as the source of the original data only |
| Official French pages (taxes, benefits, contributions) | `packs/fr/regles/`, `regles/demarches/droits/` | rates and amounts retyped, each with its address; one comes from an unofficial site, one from a press article |
| Prefectures, CAUE 13, service-public, tax administration (BOFiP), economy ministry | `regles/urbanisme/fr-*.toml` | thresholds, time limits and values retyped, each with its address; two values per square metre come from a press article |
| Angers Loire Métropole (price sheet, council votes), service-public, justice.fr | `regles/services/fr-*.toml` | prices, rates and time limits retyped, each with its address |
| Unédic, housing ministry's brochure, unofficial sites | `packs/fr/regles/`, `regles/versements/` | rates, amounts and time limits retyped, each with its address or its article |
| INPI fees, farm aid, energy voucher and electricity prices, read on secondary sites | `packs/fr/metiers/`, `regles/entreprises/`, `regles/agriculture/`, `regles/energie/` | figures retyped, each file names where it was read and what is missing |
| Education ministry (scales of school grants), service-public.gouv.fr, justice.fr, ameli.fr, and secondary sites | `packs/fr/metiers/`, `regles/vie_civile/`, `regles/ecole/`, `regles/sante/` | figures retyped, each file names where it was read and what is missing; pupils, voters and patients are invented |
| BOFiP, tax forms, French customs | `packs/fr/regles/`, `regles/impots/`, `regles/douane/`, `modules/fiscalite/epreuves.py` | rates, time limits and worked examples retyped, each with its reference. BOFiP is under Licence Ouverte 2.0 |
| DGFiP (Ircom, 2042 returns), Insee, Cnaf, Drees | `packs/fr/foyers/` | Licence Ouverte 2.0 for DGFiP; totals retyped from the others, each with its address. `echantillon.csv` is computed here: no real household |
| Insee (survey of incomes, published tables), Drees | `packs/fr/foyers/niveaux.toml` | open tables of the survey, rounded as published, and effects quoted with their address; the survey file itself is confidential and is not used |
| Insee (population projections, distributed accounts, employment, wages), Drees, Depp, social security, Haut-commissariat à la stratégie et au plan | `packs/fr/generations/` | Licence Ouverte 2.0 for Insee, Drees and Depp; the others are a few figures quoted with their address. `profils.toml` says what was drawn between published points |
| Insee (firms by size and sector), Banque de France, ACPR | `packs/fr/entreprises/` | Licence Ouverte 2.0 for Insee; the others are a few figures quoted with their address |
| OECD (emissions, development aid), IMF (Fiscal Monitor) | `traites/extraits/` | as for the OECD and the IMF above |
| OECD (development aid, balanced trade in goods by partner and product) | `packs/aide_commerce/extraits/` | CC BY 4.0, as above |
| Oesterreichische Nationalbank, Insee, CAE, European Commission | `hypotheses/aide_commerce_publies.toml`, `scenarios/commerce/` | a few estimates and tariffs quoted, each with its source |
| NATO (defence spending), read in its 2025 tables, then on two press pages for 2025 and 2026 | `traites/saisies/` | figures retyped, each with its address |
| UN, WTO, NATO, Council of the EU, IMF (membership, contributions, populations, votes) | `packs/organisations/` | figures retyped, sources in each `pack.toml` and `decisions.toml`; UN and WTO accession dates read on Wikipedia, IMF votes in an arXiv article |
| Insee (incomes, housing, jobs by department, regional accounts), SDES | `packs/fr/territoires/` | Licence Ouverte 2.0; two figures of SDES and one of Insee are quoted with their address in `territoires.toml` |
| French budget department, performance reports and State jobs | `packs/fr/performance/`, `packs/fr/regalien/extraits/emplois.csv` | Licence Ouverte 2.0 |
| French State property department (buildings at the end of 2021), Dinum (big IT projects), budget department (pay in the 2025 bill) | `packs/fr/etat/extraits/` | Licence Ouverte 2.0; buildings added up here, without their addresses |
| Senate reports, press articles on two decrees | `packs/fr/etat/etat.toml`, `regles/etat/fr.toml` | figures retyped, each with its address |
| Studies and official documents on past reforms | `packs/*/evaluations/` | a few figures quoted, each with its address |
| OpenFisca-France | `tests/openfisca/resultats.json` | its answers to our test cases only; OpenFisca itself is under the AGPL and is not included |

`extraits/` holds observations as published, reduced to the series used. The files beside them, and every result, are computed or
retyped here: they are not the publishers' and do not commit them. Figures quoted from a study or a page name it on the spot.
