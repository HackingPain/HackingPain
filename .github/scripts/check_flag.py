"""Check a CTF submission issue and update the public scoreboard.

Runs in GitHub Actions on `issues: opened` with the `flag` label. Players never post a flag: they post
sha256("<github-username>:<flag>"), which proves they hold the flag without revealing it, and is worthless to
anyone else. The flags themselves live only in the CTF_FLAGS repository secret and are never printed.

Inputs (environment, never interpolated into a shell): FLAGS, ISSUE_BODY, ISSUE_USER, ISSUE_NUMBER, REPO, GH_TOKEN.
"""
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "scoreboard.json"
SVG = ROOT / "assets" / "scoreboard.svg"
OWNER = "hackingpain"
MAX_ISSUES_PER_DAY = 10
MAX_PROOFS_PER_ISSUE = 6
NAMES = {
    "1-source": "Unrendered",
    "2-beacon": "Beacon",
    "3-postcard": "Postcard",
    "4-history": "Deleted",
    "5-offmap": "Off the map",
    "6-xor": "In the name",
}


def proof(user, flag):
    return hashlib.sha256(f"{user}:{flag}".encode()).hexdigest()


def proofs_in(body):
    found = []
    for h in re.findall(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])", body or ""):
        h = h.lower()
        if h not in found:
            found.append(h)
    return found


def leaked(body):
    return bool(re.search(r"HP\s*\{", body or "", re.I))


def check(flags, user, body, data, now, issues_today):
    """Pure decision function. Returns (reply, close_reason, changed). Mutates data only when a new signal counts,
    so wrong guesses never create commits. issues_today counts this user's flag issues today, this one included."""
    if user.lower() == OWNER:
        return "The owner cannot play this CTF. Nothing recorded.", "not_planned", False
    if issues_today > MAX_ISSUES_PER_DAY:
        return (f"Limit reached: {MAX_ISSUES_PER_DAY} submissions per day (UTC). Nothing checked.",
                "not_planned", False)
    found = proofs_in(body)
    if not found:
        return ("No proof found. Post sha256(\"<your-username>:<flag>\") as 64 hex characters. "
                "See the README for the exact command.", "not_planned", False)
    found = found[:MAX_PROOFS_PER_ISSUE]
    names = {user, user.lower()}
    hits = [fid for fid, flag in flags.items() if any(proof(n, flag) in found for n in names)]
    solved = data.get("players", {}).get(user, {}).get("solved", {})
    new = [fid for fid in hits if fid not in solved]
    if new:  # only a new solve touches the data
        player = data.setdefault("players", {}).setdefault(user, {"solved": {}})
    else:
        player = {"solved": solved}
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    firsts = data.setdefault("first_blood", {})
    for fid in new:
        player["solved"][fid] = stamp
        firsts.setdefault(fid, {"user": user, "at": stamp})
    total = len(flags)
    got = len(player["solved"])
    if not hits:
        return (f"None of those proofs match a signal. You hold {got}/{total}.", "not_planned", False)
    lines = [f"Signal confirmed: {NAMES.get(f, f)}" + (" (first blood!)" if firsts[f]["user"] == user and f in new
                                                       else "") for f in hits if f in new]
    if not lines:
        lines = ["Already counted. Nothing new."]
    lines.append(f"You hold {got}/{total}." + (" Every signal found. Respect." if got == total else ""))
    return "\n".join(lines), "completed", bool(new)


def render(data, total):
    players = data.get("players", {})
    rows = sorted(((len(p["solved"]), max(p["solved"].values()) if p["solved"] else "~", u)
                   for u, p in players.items() if p["solved"]), key=lambda r: (-r[0], r[1]))[:10]
    w, h = 900, 120 + max(1, len(rows)) * 30
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
           f'role="img" aria-label="CTF scoreboard">',
           '<style>text{font-family:ui-monospace,Consolas,Menlo,monospace}</style>',
           f'<rect width="{w}" height="{h}" rx="12" fill="#07090d" stroke="#1f3b2c"/>',
           '<text x="28" y="40" fill="#39ff88" font-size="18" font-weight="700">$ cat scoreboard.txt</text>',
           f'<text x="{w - 28}" y="40" fill="#5c7a68" font-size="13" text-anchor="end">updated by the checker on '
           f'every valid submission</text>',
           '<text x="28" y="76" fill="#5c7a68" font-size="15" xml:space="preserve">RANK  PLAYER                        SIGNALS   '
           'LAST FIND (UTC)</text>']
    if not rows:
        out.append('<text x="28" y="110" fill="#c8ffe0" font-size="15" xml:space="preserve">  --  nobody yet. first blood is open.'
                   '</text>')
    for i, (n, last, user) in enumerate(rows):
        y = 110 + i * 30
        bar = "".join("#" if k < n else "." for k in range(total))
        col = "#ffd166" if n == total else "#c8ffe0"
        when = last[:16].replace("T", " ")
        line = escape(f"{i + 1:>3}.  {user[:28]:<28}  [{bar}] {n}/{total}   {when}")
        out.append(f'<text x="28" y="{y}" fill="{col}" font-size="15" xml:space="preserve">{line}</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, text=True, **kw)


def main():
    flags = json.loads(os.environ["FLAGS"])
    if not isinstance(flags, dict) or not flags:
        sys.exit("CTF_FLAGS secret is missing or empty")
    user = os.environ["ISSUE_USER"]
    num = os.environ["ISSUE_NUMBER"]
    repo = os.environ["REPO"]
    data = json.loads(DATA.read_text(encoding="utf8"))
    now = dt.datetime.now(dt.timezone.utc)
    listed = run(["gh", "issue", "list", "-R", repo, "--author", user, "--label", "flag", "--state", "all",
                  "--search", f"created:>={now:%Y-%m-%d}", "--limit", "100", "--json", "number"],
                 capture_output=True).stdout
    issues_today = max(1, len(json.loads(listed or "[]")))
    reply, reason, changed = check(flags, user, os.environ.get("ISSUE_BODY", ""), data, now, issues_today)
    if changed:
        DATA.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf8")
        SVG.write_text(render(data, len(flags)), encoding="utf8")
        run(["git", "config", "user.name", "github-actions[bot]"])
        run(["git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"])
        run(["git", "add", str(DATA), str(SVG)])
        if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode:
            run(["git", "commit", "-q", "-m", f"scoreboard: submission #{num}"])
            for attempt in range(3):
                if subprocess.run(["git", "push", "-q"]).returncode == 0:
                    break
                run(["git", "pull", "-q", "--rebase"])
            else:
                sys.exit("push failed three times")
    if leaked(os.environ.get("ISSUE_BODY", "")):
        Path("redacted.md").write_text("[redacted by the checker: a raw flag was posted here]\n", encoding="utf8")
        run(["gh", "issue", "edit", num, "-R", repo, "--body-file", "redacted.md"])
        reply = ("You posted a raw flag, so I redacted the issue. Post only the SHA-256 proof.\n\n" + reply)
    Path("reply.md").write_text(reply + "\n", encoding="utf8")
    run(["gh", "issue", "comment", num, "-R", repo, "--body-file", "reply.md"])
    run(["gh", "issue", "close", num, "-R", repo, "--reason", "completed" if reason == "completed" else "not planned"])


if __name__ == "__main__":
    main()
