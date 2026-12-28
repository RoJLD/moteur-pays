# federation

Institutions that ask each other for data, each on its own machine, with no central base and nobody in the middle. The readings
allowed, the logs and what a person sees are those of `modules/echanges`; this adds the distance.

```
python -m modules.federation.exemple     # two servers on this machine, a newcomer, a stolen key
```

| File | What it does |
|---|---|
| `annuaire.py` | the list of members, their address and public key: a chain that each member keeps and checks for itself |
| `noeud.py` | one institution: it asks, it answers, it compares its log with another's |
| `reseau.py` | the same messages over https |
| `signature.py` | Ed25519 signatures, with the standard library |
| `regles/federation/` | share of the members who must agree, how long a message holds, its size |

## How a reading goes

1. Whoever asks checks its own agent, its own open request and its own copy of the rules. What it refuses never leaves.
2. It signs a message for one member. An answer is accepted only if signed by that member, for that very message.
3. The holder checks the signature, the time, that the message is new, and its own rules. If the two copies of the rule differ, it
   refuses and says so.
4. Both write the same line in their logs, and save it, before a value goes out or is shown.

`comparer` finds readings that only one log holds. Each answer also carries the fingerprint of the holder's log: whoever keeps it can
later prove that the log was rewritten. It is kept in `tetes`, in memory: write it down elsewhere.

## Who decides who is in

Nobody alone. More than half of the other members sign to let one in, to exclude one, or to give a new key to one that lost its own. A
member alone signs its change of address, its new key when it still has the old one, and its departure. If two lists part ways, the
next exchange stops and says from which line. Two proposals made at the same time follow the same line: the second must be signed
again.

## What it does not do

- The holder trusts the signed statement that a request is open. A member that lies can read what the rules allow it, one person at a
  time, and leaves a signed trace: an inspection can find it, the code cannot.
- **Not ready for real data.** The signatures match the vectors of the standard, but the code was not reviewed by a specialist and may
  leak timing. Put a reviewed library behind `signature.py` first, and keep the key in a safe place, which a file is not.
- A signature hides nothing: https does. Addresses that do not start with https are refused, except on the same machine.
- `app/` does not use it yet. No limit on the number of calls: put a web server in front.
