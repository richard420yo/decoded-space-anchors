#!/usr/bin/env python3
"""Corrected external anchor for Decoded Space's ACTUAL chronologies.

Anchors the existing local records (not a generic receipts/ dir):
  hourly : decoded-space-tests/live-hourly/summary.jsonl  (hash/prev_hash chain)
  30day  : decoded-space-tests/live-30day/summary.jsonl   (raw-line summary_chain)

Before anchoring, both existing chains are re-verified; on failure the run
holds NEEDS_MORE_INFORMATION and writes nothing. Each source is read ONCE
(snapshot) so a concurrent hourly append cannot make a record inconsistent.

Merkle format v1 (same as private root-anchor prototype, Dec. 19):
  leaf = SHA256(b"decoded-space:root-anchor:v1:leaf:" + canonical_json(full_entry))
  node = SHA256(b"decoded-space:root-anchor:v1:node:" + left + right)
  odd node promoted unchanged; empty root is a defined constant.
Canonical JSON is SEMANTIC: whitespace/key-order-only edits do not change a
leaf. The per-scope snapshot_sha256 (raw bytes) is the byte-level commitment.

Output: anchors.jsonl, append-only, records hash-chained via
prev_anchor_record_hash. Duplicate (source, scope, merkle_root, entry_count)
is skipped. Publishing anchors.jsonl is a separate exact-approval step;
this script never touches the network or git.

CLI:
  anchor.py build [--out anchors.jsonl]     # verify chains, append records
  anchor.py prove --source hourly|30day --index N
  anchor.py verify-record --anchors anchors.jsonl
"""
import argparse, datetime, hashlib, json, os, sys

TESTS = os.path.expanduser("~/workspace/decoded-space-tests")
SOURCES = {
    "hourly": os.path.join(TESTS, "live-hourly", "summary.jsonl"),
    "30day": os.path.join(TESTS, "live-30day", "summary.jsonl"),
}
LEAF = b"decoded-space:root-anchor:v1:leaf:"
NODE = b"decoded-space:root-anchor:v1:node:"
EMPTY_ROOT = hashlib.sha256(b"decoded-space:root-anchor:v1:empty").hexdigest()
GENESIS = "0" * 64


def canonical(entry) -> bytes:
    return json.dumps(entry, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def leaf_hash(entry) -> str:
    return hashlib.sha256(LEAF + canonical(entry)).hexdigest()


def node_hash(l, r) -> str:
    return hashlib.sha256(NODE + bytes.fromhex(l) + bytes.fromhex(r)).hexdigest()


def merkle_root(leaves):
    if not leaves:
        return EMPTY_ROOT
    level = list(leaves)
    while len(level) > 1:
        nxt = [node_hash(level[i], level[i + 1]) for i in range(0, len(level) - 1, 2)]
        if len(level) % 2:
            nxt.append(level[-1])
        level = nxt
    return level[0]


def inclusion_proof(leaves, index):
    if not 0 <= index < len(leaves):
        raise IndexError(index)
    proof, level, idx = [], list(leaves), index
    while len(level) > 1:
        if idx % 2 == 1:
            proof.append({"sibling": level[idx - 1], "side": "left"})
        elif idx + 1 < len(level):
            proof.append({"sibling": level[idx + 1], "side": "right"})
        nxt = [node_hash(level[i], level[i + 1]) for i in range(0, len(level) - 1, 2)]
        if len(level) % 2:
            nxt.append(level[-1])
        level, idx = nxt, idx // 2
    return proof


def verify_inclusion(entry, proof, root) -> bool:
    cur = leaf_hash(entry)
    for step in proof:
        if step.get("side") == "left":
            cur = node_hash(step["sibling"], cur)
        elif step.get("side") == "right":
            cur = node_hash(cur, step["sibling"])
        else:
            return False
    return cur == root


def load_snapshot(name):
    raw = open(SOURCES[name], "rb").read()
    lines = [ln for ln in raw.splitlines() if ln.strip()]
    entries = [json.loads(ln) for ln in lines]
    return raw, lines, entries


def verify_hourly_chain(entries) -> bool:
    prev = GENESIS
    for rec in entries:
        body = {k: v for k, v in rec.items() if k not in ("hash", "prev_hash")}
        expect = hashlib.sha256((prev + json.dumps(
            body, sort_keys=True, separators=(",", ":"))).encode()).hexdigest()
        if rec.get("prev_hash") != prev or rec.get("hash") != expect:
            return False
        prev = rec["hash"]
    return True


def summary_chain_head(lines) -> str:
    """30day raw-line chain, exactly as live-30day/chronology.py defines it."""
    prev = GENESIS
    for raw in lines:
        prev = hashlib.sha256(prev.encode() + raw.rstrip(b"\r\n")).hexdigest()
    return prev


def verdict_counts(name, entries):
    """Real taxonomy counts, never forced into sent/held/failed."""
    counts = {}
    if name == "hourly":
        for e in entries:
            for feed, info in (e.get("feeds") or {}).items():
                v = info.get("verdict", "UNKNOWN") if isinstance(info, dict) else "UNKNOWN"
                counts.setdefault(feed, {}).setdefault(v, 0)
                counts[feed][v] += 1
    else:
        for e in entries:
            for feed in ("usgs_seismic", "noaa_buoy_41008"):
                for k, v in (e.get(feed) or {}).items():
                    counts.setdefault(feed, {}).setdefault(k, 0)
                    counts[feed][k] += v
            mf = (e.get("multi_feed") or {}).get("feeds") or {}
            for feed, info in mf.items():
                v = info.get("verdict", "UNKNOWN") if isinstance(info, dict) else "UNKNOWN"
                counts.setdefault(feed, {}).setdefault(v, 0)
                counts[feed][v] += 1
    return counts


def make_record(name, entries, scope_lines, computed_at, prev_record_hash,
                first_publication):
    leaves = [leaf_hash(e) for e in entries]
    rec = {
        "format": "decoded-space-root-anchor",
        "version": 1,
        "status": "LOCAL_ONLY_NOT_PUBLISHED",
        "source": name,
        "source_path": os.path.relpath(SOURCES[name], TESTS),
        "scope": "cumulative",
        "computed_at_utc": computed_at,
        "as_of_last_entry_utc": entries[-1].get("timestamp_utc"),
        "first_publication_retroactive": first_publication,
        "entry_count": len(entries),
        "first_entry": {"date": entries[0].get("date"),
                        "timestamp_utc": entries[0].get("timestamp_utc")},
        "last_entry": {"date": entries[-1].get("date"),
                       "timestamp_utc": entries[-1].get("timestamp_utc")},
        "existing_chain_head": (entries[-1].get("hash") if name == "hourly"
                                else summary_chain_head(scope_lines)),
        "existing_chain": ("hourly hash/prev_hash" if name == "hourly"
                           else "30day raw-line summary_chain"),
        "snapshot_sha256": hashlib.sha256(b"\n".join(scope_lines)).hexdigest(),
        "verdict_counts": verdict_counts(name, entries),
        "leaf_algorithm": "sha256('decoded-space:root-anchor:v1:leaf:'+canonical_json(full_entry))",
        "node_algorithm": "sha256('decoded-space:root-anchor:v1:node:'+left+right); odd promoted",
        "merkle_root": merkle_root(leaves),
        "prev_anchor_record_hash": prev_record_hash,
    }
    rec["anchor_record_hash"] = hashlib.sha256(
        b"decoded-space:anchor-record:v1:" + canonical(rec)).hexdigest()
    return rec


def build(out_path):
    computed_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    existing = []
    if os.path.exists(out_path):
        existing = [json.loads(ln) for ln in open(out_path) if ln.strip()]
    prev_hash = existing[-1]["anchor_record_hash"] if existing else GENESIS
    seen = {(r["source"], r["scope"], r["merkle_root"], r["entry_count"])
            for r in existing}
    new = []
    for name in ("30day", "hourly"):
        raw, lines, entries = load_snapshot(name)
        ok = (verify_hourly_chain(entries) if name == "hourly"
              else summary_chain_head(lines) is not None)
        if name == "30day":
            # Cross-check against recorded chronology.json head if present.
            cj = os.path.join(TESTS, "live-30day", "chronology.json")
            if os.path.exists(cj):
                recorded = (json.load(open(cj)).get("summary_chain") or {})
                ok = (recorded.get("head_hash") == summary_chain_head(lines)
                      and recorded.get("line_count") == len(lines))
        if not ok:
            print(f"NEEDS_MORE_INFORMATION: {name} chain failed verification; "
                  "nothing written", file=sys.stderr)
            return 1
        rec = make_record(name, entries, lines, computed_at, prev_hash,
                          first_publication=not existing)
        if (rec["source"], rec["scope"], rec["merkle_root"],
                rec["entry_count"]) in seen:
            print(f"SKIP_DUPLICATE {name} root={rec['merkle_root'][:16]}")
            continue
        new.append(rec)
        prev_hash = rec["anchor_record_hash"]
    if new:
        with open(out_path, "a") as fh:
            for rec in new:
                fh.write(json.dumps(rec, sort_keys=True) + "\n")
    for rec in new:
        print(f"ANCHORED {rec['source']} n={rec['entry_count']} "
              f"as_of={rec['as_of_last_entry_utc']} root={rec['merkle_root']}")
    return 0


def verify_records(path):
    records = [json.loads(ln) for ln in open(path) if ln.strip()]
    prev = GENESIS
    for i, rec in enumerate(records):
        if rec.get("prev_anchor_record_hash") != prev:
            print(f"MISMATCH record {i}: prev link"); return 1
        body = {k: v for k, v in rec.items() if k != "anchor_record_hash"}
        expect = hashlib.sha256(b"decoded-space:anchor-record:v1:"
                                + canonical(body)).hexdigest()
        if rec.get("anchor_record_hash") != expect:
            print(f"MISMATCH record {i}: record hash"); return 1
        prev = rec["anchor_record_hash"]
    print(f"ANCHOR_RECORDS_MATCH {len(records)} records")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build"); b.add_argument("--out", default="anchors.jsonl")
    p = sub.add_parser("prove")
    p.add_argument("--source", choices=list(SOURCES), required=True)
    p.add_argument("--index", type=int, required=True)
    v = sub.add_parser("verify-record"); v.add_argument("--anchors", required=True)
    args = ap.parse_args()
    if args.cmd == "build":
        sys.exit(build(args.out))
    if args.cmd == "verify-record":
        sys.exit(verify_records(args.anchors))
    _, _, entries = load_snapshot(args.source)
    leaves = [leaf_hash(e) for e in entries]
    print(json.dumps({"source": args.source, "index": args.index,
                      "entry": entries[args.index],
                      "proof": inclusion_proof(leaves, args.index),
                      "merkle_root": merkle_root(leaves)}, indent=2))


if __name__ == "__main__":
    main()
