# app

A group proposes a text, sees what it costs, amends it, debates it, meets, votes, signs and publishes. Python alone, no package.

```
python -m app essai            # an invented group, gone when the app stops
python -m app                  # your group, kept in donnees/groupe.db
python -m app ailleurs.db --port 8001
```

Open the address it prints. In the trial you may act as any member; elsewhere each person signs in with a passkey (fingerprint,
face or PIN of their device).

**It listens on this machine only.** Passkeys are tied to `localhost`, so members use the same computer. Putting it online needs
HTTPS, a domain name, backups and a review: none is done.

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

## What is kept

- Everything that happened is a chain of events in one SQLite file. Changing a past event breaks the chain, and the app then
  refuses to start. Cutting off the end does not show unless someone noted the register's fingerprint elsewhere.
- Events hold a random identifier, never a name. Names and passkeys sit apart: when someone leaves they are erased, and the
  decisions stay valid. What a person wrote in a text or an argument stays.
- No email, no phone number. An invitation is a link: 30 days, one use, can be revoked, and only its fingerprint is stored.
- Accesses are logged. Organisers read the whole log, each member the lines about them.

## Limits

- Whoever holds the machine can read the file. In a secret ballot, who voted and what was voted are stored apart, without a link
  between them, but secrecy still rests on trusting that machine.
- Votes on a text are for, against or abstain.
- Costing covers France, for amounts and for figures of tax and benefit law, not for new formulas. It gives orders of magnitude,
  not an official figure. A change of law takes about five seconds to cost, and everyone waits meanwhile.
