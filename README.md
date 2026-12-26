# Decoded Space — External Anchors

Public anchor log for Decoded Space chronologies (decodedspace.io).

`anchors.jsonl` publishes dated Merkle roots of our chronology logs.
Once a root is published, entries under it cannot be silently rewritten,
truncated, or reordered — anyone holding an entry and its inclusion
proof can check it against the published root. Anchor records are
hash-chained (`prev_anchor_record_hash`); corrections append new
records referencing old ones, never rewrite.

## First anchor (2026-12-26, retroactive)

The first two records are labeled `first_publication_retroactive: true`:

- **30day** — 12 cumulative entries, Dec. 14 → Dec. 25, 2026
  - Merkle root: `70da07ce8efeb318b5d9177d611ca7d097d24a775f2770aa49f9b1aed52e41f6`
- **hourly** — 221 cumulative entries, Dec. 17 → Dec. 26, 2026 (05:29 UTC)
  - Merkle root: `165149596fb2a8c000b08f0ddf5cea3318392f22d7d5c1d490ca8979a11704be`

Chronology entries themselves are not published here; roots, counts,
existing chain heads, and snapshot hashes are. Entries can be revealed
later with inclusion proofs against these roots.

## Verify

Stdlib-only Python 3.9+:

```sh
python3 anchor.py verify-record --anchors anchors.jsonl
# ANCHOR_RECORDS_MATCH 2 records
```

This checks the anchor-record hash chain. Inclusion proofs for
individual chronology entries use the leaf/node algorithms recorded in
each anchor record (`anchor.py` implements them).

`anchor.py build` produces draft records with status
`LOCAL_ONLY_NOT_PUBLISHED`; status becomes `PUBLISHED` only when a
record is actually committed to this public log.

## What this proves — and doesn't

External anchoring proves tamper-evidence after publication: published
roots cannot be silently changed without breaking the record chain and
mismatching retained copies.

It does **not** prove feed truth, completeness before anchoring, or
that pre-first-anchor history was untouched before first publication
(the first anchor is retroactive and labeled so). Tamper-evident, not
tamper-proof, and not "immutable" — GitHub or an admin could alter this
repo, which is exactly why retained copies and the hash chain matter.
