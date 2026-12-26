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
- Votes are for, against or abstain.
- Costing covers France and amounts only, not reforms that rewrite a rule. It gives orders of magnitude, not an official figure.
