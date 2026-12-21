"""Tests for the checker's decision logic. Uses made-up flags; the real ones are never in this repository.

    python tools/test_check_flag.py
"""
import datetime as dt
import hashlib
import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".github" / "scripts"))
import check_flag as c  # noqa: E402

FLAGS = {fid: f"HP{{test_{fid}}}" for fid in c.NAMES}
NOW = dt.datetime(2026, 12, 21, 12, tzinfo=dt.timezone.utc)
fails = 0


def proof(user, fid):
    return hashlib.sha256(f"{user}:{FLAGS[fid]}".encode()).hexdigest()


def expect(name, cond):
    global fails
    fails += not cond
    print(("ok   " if cond else "FAIL ") + name)


def fresh():
    return {"first_blood": {}, "players": {}}


# every single flag, for a correct and an incorrect user, counts only for the user it was made for
for fid, (maker, submitter) in itertools.product(FLAGS, [("alice", "alice"), ("bob", "alice")]):
    d = fresh()
    reply, reason, changed = c.check(FLAGS, submitter, proof(maker, fid), d, NOW, 1)
    want = maker == submitter
    expect(f"{fid} made by {maker}, sent by {submitter}: counts={want}",
           changed == want and (fid in d["players"].get(submitter, {}).get("solved", {})) == want)

# username case: proof built with lower-case login still counts
d = fresh()
expect("lower-case username proof counts", c.check(FLAGS, "Alice", proof("alice", "2-beacon"), d, NOW, 1)[2])

# owner never scores
d = fresh()
r = c.check(FLAGS, "HackingPain", proof("HackingPain", "1-source"), d, NOW, 1)
expect("owner is refused and nothing recorded", not r[2] and not d["players"])

# rate limit: the 11th issue today is not checked
d = fresh()
r = c.check(FLAGS, "alice", proof("alice", "1-source"), d, NOW, 11)
expect("11th issue of the day is refused", not r[2] and not d["players"])
expect("10th issue of the day is checked", c.check(FLAGS, "alice", proof("alice", "1-source"), fresh(), NOW, 10)[2])

# wrong / empty / raw-flag submissions never change state
for body in ["", "hello", "a" * 64, FLAGS["1-source"], proof("alice", "1-source")[:63]]:
    d = fresh()
    r = c.check(FLAGS, "alice", body, d, NOW, 1)
    expect(f"no state change for body {body[:12]!r}", not r[2] and d == fresh())

# duplicate submission: second time is not new
d = fresh()
c.check(FLAGS, "alice", proof("alice", "3-postcard"), d, NOW, 1)
r = c.check(FLAGS, "alice", proof("alice", "3-postcard"), d, NOW, 2)
expect("duplicate is not counted twice", not r[2] and len(d["players"]["alice"]["solved"]) == 1)

# first blood stays with the first solver
c.check(FLAGS, "bob", proof("bob", "3-postcard"), d, NOW, 1)
expect("first blood kept by the first solver", d["first_blood"]["3-postcard"]["user"] == "alice")

# all six in one issue; a seventh proof is ignored by the cap but six suffice
d = fresh()
body = "\n".join(proof("alice", f) for f in FLAGS)
r = c.check(FLAGS, "alice", body, d, NOW, 1)
expect("all six in one issue", len(d["players"]["alice"]["solved"]) == 6 and "Every signal" in r[0])

# proofs glued inside longer hex are not accepted
d = fresh()
expect("proof embedded in longer hex is ignored",
       not c.check(FLAGS, "alice", "ff" + proof("alice", "1-source"), d, NOW, 1)[2])

# the reply never contains a flag
d = fresh()
r = c.check(FLAGS, "alice", "\n".join(proof("alice", f) for f in FLAGS), d, NOW, 1)
expect("reply never contains a flag", not any(f in r[0] for f in FLAGS.values()))

# leak detector
expect("raw flag detected as leak", c.leaked("my flag hp{abc}") and not c.leaked(proof("a", "1-source")))

# scoreboard escapes and renders
d = {"first_blood": {}, "players": {"<x>": {"solved": {"1-source": "2026-12-21T12:00:00Z"}}}}
svg = c.render(d, 6)
expect("scoreboard escapes player names", "<x>" not in svg and "&lt;x&gt;" in svg)

print(f"\n{'ALL PASS' if not fails else str(fails) + ' FAILED'}")
sys.exit(1 if fails else 0)
