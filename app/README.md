# app

A group proposes a text, sees what it costs, amends it, debates it, meets, votes, signs and publishes. Python alone, no package.

```
python -m app essai            # an invented group, gone when the app stops
python -m app essai institution  # an empty one, to compose an institution and try it
python -m app                  # your group, kept in donnees/groupe.db
python -m app ailleurs.db --port 8001
python -m app --copie /media/usb          # also copy the group each day to another disk
python -m app --restaurer donnees/sauvegardes/groupe-2026-12-26-201500.db
```

Open the address it prints. In the trial you may act as any member; elsewhere each person signs in with a passkey (fingerprint,
face or PIN of their device).

**It listens on this machine only.** Passkeys are tied to `localhost`, so members use the same computer. Putting it online needs
HTTPS, a domain name and a security review: none is done.

## Who may do what

The group's law is data, in `regles/`: `droits/exemple-groupe.toml` for roles, and the files of the same kind for sittings, votes
and acts. They are examples to adapt; no lawyer has read them. At least one organiser always remains.

- **Delegation.** Someone who presides, signs or publishes may lend that right to another person until a date. The act then says
  for whom it was signed. A vote is lent by a proxy, for one sitting.
- **Organisations.** An association or a company can be a member and vote. People act in its name, and each event keeps who did.

## From the text to the rule

The simulator gives back a file with the figures of the law that a reform changes. Pasted into a proposal, the app checks that the
text writes each of them, and points out the rates and amounts that no rule takes up. If an amendment changes the text, the costing
no longer holds until its figures match what was voted. Once the act is in force, its rule can be downloaded as a file the engine
reads, where each figure cites its article. The app compares figures, not meaning: someone must still read that the right rule changed.

## Between two votes

- **Petition.** Anyone who may take part starts one. Once enough people sign, the group must answer by a date shown to all. Only the
  number of signatures is shown; the file does keep who signed.
- **Consultation.** The group knows who answered, not what. Answers to different questions are published apart, and none at all
  when there are too few of them to stay anonymous.
- **Participatory budget.** Members table projects, then approve those they like in a secret ballot. The method is in the group's
  rules. The outcome becomes a decision only if the assembly adopts it.

## Documents

- Each kind of document has a term, given by the group's rules with its source. Until it ends, the app refuses to destroy the file.
  A freeze, for a dispute, holds it longer. Once destroyed, its title and fingerprint stay.
- Anyone can check that a copy is, to the byte, a document filed here, and download the proof of the day it was filed. That day is
  the one this machine gave: no outside authority vouches for it.
- Reserved documents, such as payslips, are only seen by those who keep the archives, and each opening is logged.
- The search reads texts, amendments, arguments, minutes, petitions and text files. It does not read inside PDF or Word files.

## Requests

- Organisers choose which procedures of `regles/demarches/` the group offers. A copy is kept: changing the file later changes nothing here.
- When dated rules say what the answers entitle to, a member can see the amount before sending anything. Whoever answers sees the
  same calculation, may decide otherwise, and must then say why.
- Time counts by itself: a request nobody answers is late, refused or accepted, as its procedure says. The refusal page tells each
  appeal and its last day. Nobody answers their own request.
- Only the applicant and those with the right `instruire` see a request, and each opening by the latter is logged. It can be erased:
  the chain only holds a sealed fingerprint of each step. That happens on the term set in `regles/vie_privee/`.

## Payments of a benefit

- When a file of `regles/versements/` follows the procedure, a granted request shows what is due each month. Whoever answers requests
  says when it was paid: the app moves no money, and does not write it in the books.
- The person reports what changed. Months already paid are corrected: the difference is added, or must be given back, and that can be
  contested. When answers get too old, payments wait for new ones, and the box says so.
- The request is kept while it is paid, then for its term. A correction owed is noted as paid the day it is found.

## Books

- Budget, bills, payments and closing, with the rules of `modules/comptabilite/regles/`, copied into the group when it is founded.
- Every member sees the budget, the result, the balance sheet and the cash. Who is owed what, and each entry, are for those who keep
  the books. Ordering, paying, entering, voting in a budget and closing are separate rights; some rules forbid one person to do both.
- The books never forget: write a code rather than a person's name. They are chained, and the chain of the group vouches for their end.
- Not certified accounting software. No bank statement is read, though the engine can match one.

## Purchases and grants

- A group picks how it buys and how it grants, from `regles/achats/` and `regles/subventions/`, or does neither. Both need its books:
  what is promised, owed and paid is written there in the same go.
- A purchase starts with the need and its estimate, which give the procedure. Offers stay closed until the last day to answer, marks
  are kept with who gave them, and the contract waits for the time left to the other bidders to object.
- Every member sees what is bought, from whom, for how much and under which procedure. Offers, marks and points to check are for those
  who keep the books. Whoever has a link with a bidder steps back, and can no longer mark, choose or sign.
- A granted request that carries an amount, and is not a benefit, can be followed: agreement, payments, account of the use, and what must
  be given back. Whoever asked sees it all and gives the account. Nobody handles their own grant.
- The app publishes no notice, writes to no bidder and moves no money: it says what to do and keeps the dates.

## Taxes

- Organisers choose which taxes of `regles/impots/` the group collects. Their rules are copied; the dated rates they point to are read
  in the repository.
- Whoever owes declares, sees the calculation before sending anything, answers a correction, asks for more time and contests. The group
  sends notices, proposes corrections, answers, records payments and waives. Interest and surcharges come from the rules.
- The page only offers what the rules accept that day: money from a correction cannot be asked for while the time to answer runs.
- An account is seen by its holder and by those who handle taxes, never for themselves. Each opening by the latter is logged. The chain
  only holds a number and sealed fingerprints: not even who has an account.
- What the group did late or alone, or is about to lose, shows on its own page. Another page tells what goods that enter owe, and keeps
  nothing.

## Staff and goods

- Organisers choose under "Ce que fait le groupe" whether it pays staff (`regles/paie/`) and lists what it owns (`regles/patrimoine/`).
  Only rules that go with its books are offered.
- Hiring and leave go with the right `engager`, payslips with `payer`, sending the totals to the books with `ordonner`. Nobody changes
  their own contract, sets their own bonus or grants their own leave.
- A form asks what the payslip rules read, and nothing else. The payslips of a month can be read before they are established.
- A contract is seen by whoever it is about and by those who hold these rights, whose readings are logged. The books only get totals.
  When its term has passed, the box asks to erase it.
- Everyone sees what the group owns. The box tells which checks and inventories are due.
- Staff and goods each have a journal of their own (`journaux.py`); the chain of the group vouches for its end.

## A town hall

- Organisers open it under "Ce que fait le groupe", then enter the elected council. From there, rights come from the functions that
  `regles/communes/` describes (mayor, secretary, accountant), not from the roles of the group.
- The secretary prepares the agenda and calls the council, which tries each decision first. Once the sitting is over, one form says
  who came and what each vote gave. Without a quorum, the items go back to the agenda.
- What was voted becomes an act. It changes the books, the posts or the prices only once published, sent and carried out.
- Desks: council, acts, books, goods, staff, civil registers, services (canteen, hall), letters received. Everyone reads the council,
  the published acts, the books and the goods. The others open to whoever works there, and opening a file about a person is logged.
- Families are billed under a code: the books never hold their name.
- The mayor or the secretary may open two more desks. Their rules are copied that day, like the others.
  - **Land and building**: a map drawn from the plots and the plan. Anyone can try a project as often as they like, see which rules it
    breaks and what to ask for, then hand it in. The secretary asks for missing documents, the mayor answers, and silence counts as
    `modules/urbanisme` says. The tax follows a permit. Nobody answers their own request.
  - **Water and waste**: subscriptions, readings, bills, leaks, payments, each seen by the subscriber and those who work there. Anyone
    can estimate a bill, and read who really pays for the services of one area, from its published accounts.
- Its books and registers are apart from those of the group. Each is a chain, and the chain of the group vouches for its end.

## Assistants

- Organisers choose under "Ce que fait le groupe" a model of this machine, served by Ollama, or Claude, or both. Nothing is on at first. Each person
  keeps their usual one among those. The key for Claude stays in the environment of the machine: no page asks for it.
- Anyone can ask a question on the public data, or on a proposal, and search without any AI. Whoever may propose can have a draft
  written, then take it up in the usual form. A person can tell their story and get answers proposed for a request, each with their own
  words beside it. Whoever examines a request can get what to check in it; the person concerned sees that an AI read it.
- Claude only gets the question and public data. Debates, stories and requests are for the model of this machine
  (`modules/assistants` refuses the rest).
- Every answer says a machine wrote it, which quotes were not found in what it read, and which figures it read nowhere. An answer files,
  sends and decides nothing.
- One piece of work at a time, in a thread of its own that never reads the group. Answers stay in memory, for whoever asked, until the
  app stops.

## Calculations

- For a business, a farm, a home, a school, care and the events of life: what to do and by when, what it costs, what is paid and which
  day (`calculs.py`, over `modules/{entreprises,agriculture,energie,vie_civile,ecole,sante}`).
- Everyone who reads the group may use them. Nothing typed there is kept, and it never goes into an address.
- Each page names its source and what it leaves out. The rules are French, read in December 2026, and no professional has read them.
  The points that share out school places are invented.
- The PAC is the campaign of 2026, and school grants the year 2026-2027.

## What the State pays a commune

- Search any commune of mainland France by name or code, from the page of calculations: each part of the State's grant in 2025, what
  the app finds by applying the legal formula itself, why the commune gets it or not, and what one scenario would change for it.
- Public figures, frozen in `packs/`: nothing is fetched or kept. The first look computes the whole country twice, in ten seconds or
  so; it starts as soon as the search page opens. When the app cannot find the amount paid, the page says so.

## Requests that read the registers

- An organiser ties the two under "Ce que fait le groupe". Whoever examines a request can then read what the rule lists for it, without
  the right to keep the registers: an address, or a yes or no that hides the date of birth.
- Two logs, one on each side, hold who read what and why, never the values. The person sees each line, can report it, and someone else
  than the reader answers. A refused attempt is logged too. The lines go after twelve months.
- An account tied to a member's record can have a form filled in from it. A name that someone typed is never enough.
- The rules given are examples: the regulations they name are invented.

## Health record

- Only in the trial, with invented people: no group can turn it on, because this app is not a certified host for health data. Records
  stay in memory (`sante.py`).
- The patient lets professionals read, hides documents, blocks people, and sees each reading. An urgent one is always looked into.
- Which profession reads which document is invented, and each page says so.

## Registers

- People, organisations, addresses and goods, as `regles/registres/` describes them, for those with the right `tenir` only. Opening a
  record about a person is logged.
- A change says from which day it is true. The page can be read as it was on a day, and as it was known on another.
- Erasing removes what a record said, from the history too, and again if an older copy is restored.

## An association

- Whoever creates the group may say it is an association and pick its statutes, from `regles/associations/`. They are copied, with the
  rules they name. The group's registers and books then serve the association too, so nothing is written twice.
- Someone ties the account of a member to their record, never their own. The member then sees their fee and their meetings. **An office
  gives rights in the association, a role gives rights in the group**: neither gives the other.
- The officers enrol members, call and cash fees, note gifts, and call general meetings. What is on the agenda is tried first, so
  that nothing impossible is voted.
- A meeting is written down afterwards: who came, proxies, votes, second round. The minutes are read once before they are kept, then what
  was adopted applies: accounts, budget, fees, officers. People do not vote on their own screen there, unlike in the group's sittings.
- A current member's record cannot be closed from the registers: the departure is noted in the association, which ends their offices.

- When the last year of accounts is about to end, whoever keeps the books opens the next one there.

## An institution composed in the app

- In a group that is not an association, whoever organises it picks what an institution does (fees, gifts, shares, sales, a surplus kept or
  shared, votes that count at once or once published), then its settings, on forms filled in beforehand. Nobody touches the code.
- That writes the same rule files as `regles/institutions/`, which can be downloaded: `modules/institution/` runs them. They can change
  until the institution is founded, not after.
- **The app checks that the settings go together, not that the law allows them.** Each page of it says so.
- The pages of the association then serve, with only the forms that its pieces need: shares bought and given back, sales, dividends paid.
- When votes wait, each one is a numbered decision. Someone notes that it was published, or sent, then has it carried out. The app
  gives the text to post, and posts nothing itself.
- Shares need the accounts of a cooperative, and members a register that says who belongs. The app puts them in place while the books
  and registers of the group are empty, and refuses after.
- In a trial, `/entree` moves the clock forward: a day, sixteen days, a year. A real group has no such button.

## The box

Each person has one: what waits for them, what happened since they last looked, and their letters with the group. What waits goes away
once done. **Nothing is sent**: no email, no text message, so people must open the app to know. Letters are private and stay out of the
chain, so they can be erased. When someone from the group opens them, the person sees it in their own access log. A letter proves
nothing: it is not signed or fingerprinted.

## What is kept

- Everything that happened is a chain of events in one SQLite file. Changing a past event breaks the chain, and the app then
  refuses to start. Cutting off the end shows only against a copy, or if someone noted the register's fingerprint elsewhere.
- Events hold a random identifier, never a name. Names and passkeys sit apart: when someone leaves they are erased, and the
  decisions stay valid. What a person wrote in a text or an argument stays.
- No email address, no phone number. An invitation is a link: 30 days, one use, can be revoked, and only its fingerprint is stored.
- Accesses are logged. Organisers read the whole log, each member the lines about them.

- `/vie-privee` lists what is kept, why, how long and who sees it, and is open to anyone. It is written by hand in
  `pages_donnees.py`: a new kind of data needs a new line there. Terms are in `regles/vie_privee/`, and applied every day the app is open.
- Each person can download what the app holds about them, correct their name and close their account. No lawyer has read any of this.

## Copies

- When the app starts, and each day it stays open, it copies the group to `sauvegardes/`, reads the copy back and checks its chain. The
  last 14 days are kept. An organiser is told when it fails. Without `--copie`, copies share the disk of the group and its fate.
- Restoring sets the present file aside and never deletes it. Whoever closed their account since is erased again, and pending links are
  revoked. Roles, and keys of lost devices, are those of the copy: check them.
- A copy leaves out secret ballots that are not counted yet, since two copies would show who voted what. People vote again.
- Copies are not encrypted. If the last one knows events that the group's file lacks, the app refuses to start and says how to restore.

## Accessibility

Every page was run through axe-core (WCAG 2.1 A and AA) in light, dark and phone width, with no error left. This finds part of the
problems only: nobody using a screen reader has tried it, and the simulator was not checked.

## Limits

- Whoever holds the machine can read the file. In a secret ballot, who voted and what was voted are stored apart, without a link
  between them, but secrecy still rests on trusting that machine.
- Votes on a text are for, against or abstain.
- Only a member can make a request: nobody can file one for a person who has no account. The day of the decision counts as the day the
  person learned it. Days off are weekends only, without public holidays.
- A purchase cannot be split into lots, and offers are typed in by whoever buys: nothing proves when a bidder sent theirs, and whoever
  holds the machine can read them early.
- What a purchase holds, bidders' names included, is never erased. A bill or a payment can be entered late, other steps are dated today.
- Taxes: no tax lawyer or accountant has read these rules, and the pages say so. The app does not know who must declare what. A payment
  cannot be dated before the last thing written on the account, nothing goes in the books of the group, accounts are never erased, and
  returns to check are not drawn here.
- **Do not run a real municipality with this**: nobody from a town hall, a prefecture or a court has read it. Civil acts are working
  copies, and the signed register alone counts. Nothing is published or sent by the app itself.
- The plan and the plots are invented, and no architect or surveyor has read the rules. A building is a rectangle along the axes of the
  map. The app keeps the list of documents handed in, not the drawings. A neighbour cannot contest a permit here.
- Bills for water and waste are not sent, nor written in the books of the town: such a service has books of its own. Reminders are
  shown, not sent. How long to keep permits and closed subscriptions is for the town to set: nothing asks to erase them.
- An AI has only been tried here with scripted answers: its quality depends on the model. What someone types to Claude leaves the
  machine; only e-mail addresses, phone, social security and account numbers stop it. Attached files are not read. Every member can ask,
  without a limit on what Claude costs.
- The name of a councillor stays in the acts and minutes after their account is closed.
- **Do not pay anyone with this yet**: no payroll professional has read it, nothing is declared, and rates stop at the end of 2026. When
  the file of a pay changes, organisers take the new rates themselves.
- Closing an account leaves the register record of the same person, even when the association ties the two.
- A group cannot take the statutes of `regles/associations/` after it is founded, and an institution cannot change its rules once created.
- One institution to a group. Few settings are asked: no fees starting on a fixed day, no floor for the
  capital, no tax receipts. The files of `regles/institutions/` can say all of that, and the app does not take them in.
- A sale is dated the day it is written down. What each member bought stays in the journal of the institution.
- A group founded before requests and registers existed has neither, since its rules were copied that day.
- Costing covers France, for amounts and for figures of tax and benefit law, not for new formulas. It gives orders of magnitude,
  not an official figure. A change of law takes about five seconds to cost, and everyone waits meanwhile.
