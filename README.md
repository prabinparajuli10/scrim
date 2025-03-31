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

## Two things the brief asks for that fight each other

**Descriptions.** The brief says mirror the descriptions. Descriptions are also
where the seller's bottom line gets pasted. So a description is split rather
than copied: everything above a marker line crosses, everything below it does
not. A description with no marker at all is treated as internal, because a
description nobody has reviewed is not evidence that it is safe to publish.

There is a second pass over the part that does cross, matching phrases like
"walk-away" and "commission". If it hits, the whole task is **held** rather
than published with the phrase removed. Stripping a sentence out and publishing
the rest assumes the rest is fine, and if the policy cannot decide that, a
person should.

**Custom fields.** "Mirror all custom fields" is stated, but an enum's option
IDs are different objects in two different projects. Copying `eo_2` from one
project to another either errors or silently lands on the wrong option, which
is how a property ends up showing Settled when it is Withdrawn. Values are
matched by option **name**, and every field is mapped source gid to target gid
explicitly.

## Sync details

Mirrored tasks are tracked in a mapping table keyed on the source gid, not
matched back by task name. Name matching works until two properties on the same
street get listed, and then it merges two transactions.

The content hash is of the **redacted output**, not the source task. Hashing the
source would re-push a task every time somebody edits an internal-only field,
which is most edits.

`build_plan` also reads what the client project actually contains rather than
trusting that hash. That started as a bug: drift was detected correctly and the
repair did nothing, because the stored hash only records what we last meant to
write. It cannot see an agent or a client editing the shared project directly,
and they can, since sharing it is the entire point. It also cannot see a write
that half failed. Verifying costs one extra page of reads.

The sync is one way by construction. There is no code path that reads a change
out of the client project and writes it back.

## Pointing it at a real workspace

```
export SCRIM_ASANA=https://app.asana.com
export SCRIM_TOKEN=your-personal-access-token
python run.py plan
```

`scrim/asana.py` is the only file that speaks HTTP. It follows `next_page.offset`
rather than counting pages, and always sends `opt_fields`, which is why the stub
returns only a gid and a name when you forget it.

## Layout

```
run.py               CLI: plan, explain, sync, holds
policy.toml          what is allowed to cross
scrim/redact.py      pure functions: task in, redacted task out, plus reasons
scrim/mirror.py      the sync, the mapping table, drift verification
scrim/asana.py       API stub and client
scrim/workspace.py   a synthetic agency, with canaries planted in internal data
```
