# Scrim

The redacting mirror. A scrim is the theatre cloth that is opaque or
transparent depending on which side the light is on, which is roughly the job.

## Running it

Python 3.11 or newer, standard library only. A local Asana API stub is
included, so this runs with no workspace and no token.

```
python run.py plan
python run.py explain task_1000
python run.py sync
```

## The command to run in front of the client

```
python run.py explain task_1000
```

```
14 Marlowe Street  task_1000

crosses into the client project
  name              14 Marlowe Street
  section           Live Listings
  Status            Listed
  List Price        875000
  Agent             Nadia Okonkwo
  Settlement Date   2026-12-22

  description:
    14 Marlowe Street. Two bedroom, weatherboard, 2 bathroom.
    Inspections Saturday 11am.

stays internal
  custom field Seller Walk-Away is not on the allowlist
  custom field Commission Split is not on the allowlist
  custom field Vendor Motivation is not on the allowlist
  custom field Internal Notes is not on the allowlist
  3 subtasks
  2 comments
  1 activity entries
  1 attachments
```

The question behind the brief is "can you promise my sellers' numbers stay
private". That list is a better answer than a paragraph.

## Deny by default

`policy.toml` is an allowlist. A field that is not named there does not appear
in the mirror, so adding a new internal field to the main project is safe: it
stays internal until somebody deliberately adds a line.

The other shape, copy everything except a blocklist of known-private things,
fails the first time anybody invents a field, and nobody notices until a client
reads it. On a project shared with buyers and sellers that is the wrong way for
the default to fail.

