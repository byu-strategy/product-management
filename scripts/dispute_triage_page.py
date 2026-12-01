"""Scott's dispute triage surface: one local page, every open dispute grouped by student, with all the facts.

    cd ~/hubs/courses && python3 ~/courses/product-management/scripts/dispute_triage_page.py [--sprints 3 4 5] [--all] [--no-canvas]

For each student who disputed: their scores per sprint, Loom and repo, every dispute (the deduction, the rule,
the grader's reason and the passage it rests on, the student's argument and evidence, the triage finding and
recommendation), the Loom frames, and what they wrote on Canvas or to the Slack bot. Messages from students
with no dispute get their own section. Each dispute has copy buttons for the /resolve-dispute command.

Reads, never writes, grading data: sprint-N/disputes/<ticket>/dispute.json (run `disputes.py pull` first, or
let this script pull open tickets), sprint-N/disputes/_triage/triage.md (written by the triage agents),
results/, packets, grades.csv. Writes one file: _data/product-management/grading/disputes-triage.html (mode
600). Student data: local only, never published (Scott, 2026-12-01).
"""
import argparse
import csv
import html
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HUB = Path.home() / "hubs/courses"
G = HUB / "_data/product-management/grading"
S = Path(__file__).resolve().parent
OUT = G / "disputes-triage.html"
COURSE = 36977
ASSIGN = {n: v for n, v in {1: 1500870, 2: 1506686, 3: 1506690, 4: 1506692, 5: 1506694, 6: 1506696}.items()}

e = lambda s: html.escape("" if s is None else str(s))


def load_json(p):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return None


def open_tickets(n):
    r = subprocess.run([sys.executable, str(S / "disputes.py"), "--sprint", str(n), "list"], cwd=HUB,
                       capture_output=True, text=True)
    return [l.split()[0] for l in r.stdout.splitlines() if re.match(r"^[0-9a-f]{8}\s", l)]


def pull(t):
    subprocess.run([sys.executable, str(S / "disputes.py"), "pull", t], cwd=HUB, capture_output=True, text=True)


def parse_triage(n):
    """ticket -> {rec, kind, pts, shows, argument} from the triage notes (table rows or ### sections)."""
    f = G / f"sprint-{n}/disputes/_triage/triage.md"
    out = {}
    if not f.exists():
        return out
    txt = f.read_text()
    for line in txt.splitlines():
        m = re.match(r"^\|\s*([0-9a-f]{8})\s*\|(.*)\|\s*$", line)
        if m:
            cells = [c.strip() for c in m.group(2).split("|")]
            if len(cells) >= 6:
                out[m.group(1)] = {"argument": cells[2], "shows": cells[3], "rec": cells[4], "pts": cells[5]}
    for m in re.finditer(r"^### ([0-9a-f]{8})\s+(.*?)\n(.*?)(?=^### |^## |\Z)", txt, re.S | re.M):
        body = m.group(3)
        arg = re.search(r"- Argument:\s*(.*?)(?=\n- |\Z)", body, re.S)
        ev = re.search(r"- Evidence:\s*(.*?)(?=\n- |\Z)", body, re.S)
        rec = re.search(r"- Recommendation:\s*(.*?)(?=\n- |\n\n|\Z)", body, re.S)
        out[m.group(1)] = {"argument": arg and " ".join(arg.group(1).split()), "shows": ev and " ".join(ev.group(1).split()),
                           "rec": rec and " ".join(rec.group(1).split()), "pts": ""}
    for t, v in out.items():
        r = (v.get("rec") or "").upper()
        v["kind"] = "scott" if r.startswith("SCOTT") else "restore" if r.startswith("RESTORE") else "keep" if r.startswith("KEEP") else "none"
        m = re.search(r"RESTORE\s+(\d+)", r)
        v["restore"] = int(m.group(1)) if m and v["kind"] == "restore" else 0
        if "(LEAN" in r or "LEAN " in r:
            v["lean"] = True
    notes = re.split(r"\n(?=## |\*\*Scott|Overlaps|Where several)", txt)
    return out


def md_inline(s):
    s = e(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    return s


def canvas():
    env = dict(l.strip().split("=", 1) for l in open(HUB / ".env.local") if "=" in l and not l.startswith("#"))
    base = env["CANVAS_API_URL"].strip('"').rstrip("/")
    base += "" if base.endswith("/api/v1") else "/api/v1"
    return base, {"Authorization": "Bearer " + env["CANVAS_API_TOKEN"].strip('"')}


def canvas_messages(sprints, roster):
    """Student comments on sprint Wrap-ups since the sprint, and recent inbox threads, keyed by net_id."""
    import requests
    base, h = canvas()
    me = requests.get(f"{base}/users/self", headers=h).json()["id"]
    by_uid = {r["canvas_user_id"]: r["net_id"] for r in roster.values()}
    msgs = {}
    for n in sorted(set(sprints) | {max(sprints) + 1}):
        a = ASSIGN.get(n)
        if not a:
            continue
        url = f"{base}/courses/{COURSE}/assignments/{a}/submissions?include[]=submission_comments&per_page=100"
        while url:
            r = requests.get(url, headers=h)
            for s in r.json():
                nid = by_uid.get(str(s["user_id"]))
                for c in s.get("submission_comments") or []:
                    if c["author_id"] != me and nid:
                        msgs.setdefault(nid, []).append({"where": f"Canvas comment, Sprint {n} Wrap-up", "at": c["created_at"],
                                                         "text": c["comment"]})
            url = r.links.get("next", {}).get("url")
    cv = requests.get(f"{base}/conversations", headers=h, params={"per_page": 40}).json()
    for c in cv:
        if c.get("context_name", "").startswith("MSB 341") and c.get("last_authored_message_at") != c["last_message_at"]:
            full = requests.get(f"{base}/conversations/{c['id']}", headers=h, params={"auto_mark_as_read": "false"}).json()
            for m in full.get("messages", []):
                nid = by_uid.get(str(m["author_id"]))
                if nid:
                    msgs.setdefault(nid, []).append({"where": f"Canvas inbox: {c['subject']}" + (" (unread)" if c["workflow_state"] == "unread" else ""),
                                                     "at": m["created_at"], "text": re.sub("<[^>]+>", " ", m["body"])})
    return msgs


def slack_messages():
    out = {}
    f = G / "questions.jsonl"
    if f.exists():
        for line in f.read_text().splitlines():
            try:
                q = json.loads(line)
            except Exception:
                continue
            nid = q.get("net_id")
            if nid:
                out.setdefault(nid, []).append({"where": "Slack DM to Course Monitor", "at": q.get("when") or "",
                                                "text": q.get("text", "")})
    return out


def fmt_time(s):
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone()
        return d.strftime("%a %b %-d, %-I:%M %p")
    except Exception:
        return e(s)


def mmss(sec):
    return f"{int(sec) // 60}:{int(sec) % 60:02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sprints", nargs="*", type=int, default=[3, 4, 5])
    ap.add_argument("--all", action="store_true", help="include resolved disputes too")
    ap.add_argument("--no-canvas", action="store_true")
    ap.add_argument("--since", type=int, default=30, help="days of messages to show")
    a = ap.parse_args()

    roster = {}
    for n in a.sprints:
        f = G / f"sprint-{n}/grades.csv"
        if f.exists():
            for r in csv.DictReader(open(f)):
                roster.setdefault(r["net_id"], r)

    students = {}
    for n in a.sprints:
        tickets = set(open_tickets(n))
        for t in tickets:
            if not (G / f"sprint-{n}/disputes/{t}/dispute.json").exists():
                pull(t)
        tri = parse_triage(n)
        grades = {r["net_id"]: r for r in csv.DictReader(open(G / f"sprint-{n}/grades.csv"))} if (G / f"sprint-{n}/grades.csv").exists() else {}
        for d in sorted((G / f"sprint-{n}/disputes").glob("*/dispute.json")):
            j = load_json(d)
            if not j:
                continue
            t = j["ticket"]
            is_open = t in tickets
            if not is_open and not a.all:
                continue
            L, D = j["grade_dispute_links"], j["grade_deductions"]
            nid = L["net_id"]
            st = students.setdefault(nid, {"net_id": nid, "name": L.get("student_name"), "first": L.get("first_name"),
                                           "sprints": {}, "disputes": []})
            if n not in st["sprints"]:
                res = load_json(G / f"sprint-{n}/results/{nid}.json") or {}
                pk = load_json(G / f"sprint-{n}/{nid}.json") or {}
                gr = grades.get(nid, {})
                loom = pk.get("loom") or {}
                frames = [{"src": f["path"], "at": f.get("at_seconds")} for f in (loom.get("frames") or []) if isinstance(f, dict)]
                extra = sorted((G / f"sprint-{n}/disputes/_triage/vid").glob(f"{nid}-*.jpg")) if (G / f"sprint-{n}/disputes/_triage/vid").exists() else []
                for x in extra:
                    m = re.search(r"-(\d+)\.jpg$", x.name)
                    frames.append({"src": str(x), "at": int(m.group(1)) if m else None, "extra": True})
                frames.sort(key=lambda f: (f["at"] is None, f["at"] or 0))
                st["sprints"][n] = {"scores": res.get("scores") or {}, "final": gr.get("final_total"), "grades": gr,
                                    "feedback": res.get("feedback") or {}, "loom": loom.get("url"), "loom_len": loom.get("seconds"),
                                    "loom_title": loom.get("title"), "repo": pk.get("repo"), "frames": frames,
                                    "outcomes": load_json(G / f"sprint-{n}/dispute-outcomes.json") or {}}
            tv = tri.get(t, {})
            st["disputes"].append({"sprint": n, "ticket": t, "open": is_open, "status": j.get("status"), "created": j.get("created_at"),
                                   "why": j.get("why"), "evidence": j.get("evidence") or [], "ded": D, "tri": tv,
                                   "dir": str(d.parent), "resolution": j.get("resolution_note"), "points_changed": j.get("points_changed")})

    msgs = {}
    if not a.no_canvas:
        try:
            msgs = canvas_messages(a.sprints, roster)
        except Exception as ex:
            print("canvas messages skipped:", ex)
    for k, v in slack_messages().items():
        msgs.setdefault(k, []).extend(v)
    # Only what is recent enough to need an answer (default 30 days; --since to change).
    cut = (datetime.now() - __import__("datetime").timedelta(days=a.since)).strftime("%Y-%m-%d")
    msgs = {k: [m for m in v if str(m["at"])[:10] >= cut] for k, v in msgs.items()}
    msgs = {k: v for k, v in msgs.items() if v}

    for st in students.values():
        st["disputes"].sort(key=lambda d: (-d["sprint"], d["ded"].get("ded_key", "")))
        st["at_stake"] = sum(float(d["ded"].get("points") or 0) for d in st["disputes"] if d["open"])
        st["restore"] = sum(d["tri"].get("restore", 0) for d in st["disputes"] if d["open"])
        st["scott"] = sum(1 for d in st["disputes"] if d["open"] and d["tri"].get("kind") == "scott")
        st["msgs"] = sorted(msgs.get(st["net_id"], []), key=lambda m: str(m["at"]))
    others = {nid: sorted(v, key=lambda m: str(m["at"])) for nid, v in msgs.items() if nid not in students}

    OUT.write_text(render(students, others, roster, a.sprints))
    OUT.chmod(0o600)
    n_open = sum(1 for s in students.values() for d in s["disputes"] if d["open"])
    print(f"{n_open} open disputes from {len(students)} students; {len(others)} other students wrote in")
    print(OUT)


KIND_LABEL = {"restore": "Restore", "keep": "Keep", "scott": "Your call", "none": "Not triaged"}


def render(students, others, roster, sprints):
    order = sorted(students.values(), key=lambda s: (-s["scott"], -s["restore"], -s["at_stake"], s["name"] or ""))
    rail, panels = [], []
    for i, st in enumerate(order):
        kinds = {d["tri"].get("kind", "none") for d in st["disputes"] if d["open"]}
        sp = sorted({d["sprint"] for d in st["disputes"]})
        rail.append(
            f'<button class="ri" data-i="{i}" data-kinds="{" ".join(kinds)}" data-sprints="{" ".join(map(str, sp))}" '
            f'data-q="{e((st["name"] or "") + " " + st["net_id"]).lower()}">'
            f'<span class="rn">{e(st["name"])}</span><span class="rm">{e(st["net_id"])} · Sprint {", ".join(map(str, sp))}</span>'
            f'<span class="rc"><span class="pill">{sum(1 for d in st["disputes"] if d["open"])} open · {st["at_stake"]:g} pts</span>'
            + (f'<span class="pill restore">+{st["restore"]}</span>' if st["restore"] else "")
            + (f'<span class="pill scott">{st["scott"]} your call</span>' if st["scott"] else "")
            + (f'<span class="pill msg">{len(st["msgs"])} msg</span>' if st["msgs"] else "")
            + "</span></button>")
        panels.append(panel(st, i))
    oth = ""
    if others:
        items = "".join(
            f'<div class="card"><h3>{e(roster.get(nid, {}).get("name") or nid)} <span class="muted">{e(nid)}</span></h3>'
            + "".join(f'<div class="msg"><div class="mw">{e(m["where"])} · {fmt_time(m["at"])}</div><div class="mt">{e(m["text"])}</div></div>' for m in v)
            + "</div>" for nid, v in others.items())
        oth = f'<section class="panel" data-i="others"><h2 class="ph">Messages from students with no open dispute</h2>{items}</section>'
        rail.append(f'<button class="ri" data-i="others" data-kinds="msg" data-sprints="" data-q="messages">'
                    f'<span class="rn">Other messages</span><span class="rm">{sum(len(v) for v in others.values())} from {len(others)} students</span></button>')
    tot_open = sum(1 for s in students.values() for d in s["disputes"] if d["open"])
    tot_pts = sum(s["at_stake"] for s in students.values())
    tot_res = sum(s["restore"] for s in students.values())
    tot_scott = sum(s["scott"] for s in students.values())
    sprint_btns = "".join(f'<button class="f" data-sprint="{n}">Sprint {n}</button>' for n in sorted(sprints))
    return PAGE.replace("%%RAIL%%", "\n".join(rail)).replace("%%PANELS%%", "\n".join(panels) + oth).replace(
        "%%SUMMARY%%", f"{tot_open} open · {tot_pts:g} pts at stake · recommend +{tot_res} · {tot_scott} your call").replace(
        "%%SPRINTS%%", sprint_btns).replace("%%BUILT%%", datetime.now().strftime("%a %b %-d, %-I:%M %p"))


def panel(st, i):
    head = (f'<header class="sh"><div><h2>{e(st["name"])}</h2><div class="muted">{e(st["net_id"])} · goes by {e(st["first"])}</div></div>'
            f'<div class="sum">{sum(1 for d in st["disputes"] if d["open"])} open · {st["at_stake"]:g} pts at stake · recommend +{st["restore"]}'
            + (f' · <b>{st["scott"]} your call</b>' if st["scott"] else "") + "</div></header>")
    sp = ""
    for n, s in sorted(st["sprints"].items(), reverse=True):
        sc = s["scores"]
        mx = {"shipped": 20, "review": 10, "demo": 10} if n < 6 else {"shipped": 50, "review": 20, "demo": 20}
        g = s["grades"]
        ov = " ".join(f'{k[9:]} override {g[k]}' for k in ("override_shipped", "override_review", "override_demo") if g.get(k))
        sp += (f'<div class="sprint"><div class="sl">Sprint {n}</div>'
               f'<div class="scores"><span>Output <b>{e(sc.get("shipped"))}</b>/{mx["shipped"]}</span><span>Review <b>{e(sc.get("review"))}</b>/{mx["review"]}</span>'
               f'<span>Demo <b>{e(sc.get("demo"))}</b>/{mx["demo"]}</span><span>Posted <b>{e(s["final"])}</b>/40</span>'
               + (f'<span class="muted">{e(ov)}</span>' if ov else "") + "</div>"
               f'<div class="links">'
               + (f'<a href="{e(s["loom"])}" target="_blank">Loom{" " + mmss(s["loom_len"]) if s.get("loom_len") else ""}</a>' if s["loom"] else '<span class="muted">no Loom</span>')
               + (f' · <a href="{e(s["repo"])}" target="_blank">repo</a>' if s["repo"] else "")
               + f' · <a href="file://{G}/sprint-{n}/feedback/{st["net_id"]}-scott.html" target="_blank">full report</a></div></div>')
    msgs = ""
    if st["msgs"]:
        msgs = ('<section class="card"><h3>What they wrote</h3>' + "".join(
            f'<div class="msg"><div class="mw">{e(m["where"])} · {fmt_time(m["at"])}</div><div class="mt">{e(m["text"])}</div></div>' for m in st["msgs"]) + "</section>")
    cards = "".join(dispute_card(d, st) for d in st["disputes"])
    return f'<section class="panel" data-i="{i}">{head}<div class="sprints">{sp}</div>{msgs}{cards}</section>'


def dispute_card(d, st):
    D, T = d["ded"], d["tri"]
    kind = T.get("kind", "none")
    s = st["sprints"].get(d["sprint"], {})
    cat = (D.get("category") or "").lower()
    catkey = {"output": "shipped", "report and retro": "review", "review": "review", "demo": "demo"}.get(cat, cat)
    ev = ""
    for x in d["evidence"]:
        loc = x.get("local") or ""
        name = x.get("name") or x.get("url") or x.get("kind")
        if loc and (x.get("mime") or "").startswith("image/"):
            ev += f'<a href="file://{e(loc)}" target="_blank"><img class="evimg" src="file://{e(loc)}" alt="{e(name)}"></a>'
        elif loc:
            ev += f'<div><a href="file://{e(loc)}" target="_blank">{e(name)}</a> <span class="muted">{e(x.get("mime"))}</span></div>'
        elif x.get("url"):
            ev += f'<div><a href="{e(x["url"])}" target="_blank">{e(x["url"])}</a></div>'
        else:
            ev += f'<div>{e(json.dumps(x)[:300])}</div>'
    ev = ev or '<span class="muted">No evidence attached</span>'
    # frames: those near any time the deduction, excerpt ref or argument names; else all
    text = " ".join(str(v) for v in (D.get("excerpt_ref"), D.get("reason"), d.get("why"), T.get("shows")))
    times = [int(m.group(1)) * 60 + int(m.group(2)) for m in re.finditer(r"\b(\d):(\d\d)\b", text)]
    fr = s.get("frames") or []
    if catkey == "demo" or times:
        near = [f for f in fr if f["at"] is not None and (not times or any(abs(f["at"] - t) <= 20 for t in times))] or fr
        strip = "".join(f'<a href="file://{e(f["src"])}" target="_blank" class="fr{" x" if f.get("extra") else ""}"><img src="file://{e(f["src"])}" loading="lazy">'
                        f'<span>{mmss(f["at"]) if f["at"] is not None else ""}{" · re-pulled" if f.get("extra") else ""}</span></a>' for f in near)
        frames = f'<details class="frames"{" open" if catkey == "demo" else ""}><summary>Loom frames ({len(near)})</summary><div class="strip">{strip}</div></details>'
    else:
        frames = ""
    t, pts = d["ticket"], D.get("points")
    cmds = [f"/resolve-dispute {t} keep"]
    if T.get("restore"):
        cmds.insert(0, f"/resolve-dispute {t} restore {T['restore']}")
    if pts and (not T.get("restore") or T["restore"] != int(float(pts))):
        cmds.append(f"/resolve-dispute {t} restore {int(float(pts))}")
    btns = "".join(f'<button class="copy" data-copy="{e(c)}">{e(c)}</button>' for c in cmds)
    status = "" if d["open"] else f'<span class="pill">resolved: {e(d.get("resolution"))}</span>'
    return f'''<article class="dc k-{kind}" data-kind="{kind}" data-sprint="{d["sprint"]}">
<div class="dh"><div><span class="tk">{e(t)}</span> <span class="muted">Sprint {d["sprint"]} · {e(D.get("category"))} · {e(D.get("ded_key"))} · filed {fmt_time(d["created"])}</span></div>
<div><span class="pill pts">−{e(pts)}</span> <span class="pill {kind}">{KIND_LABEL[kind]}{(" " + str(T["restore"])) if T.get("restore") else ""}{" (lean)" if T.get("lean") else ""}</span> {status}</div></div>
<h3>{md_inline(D.get("what"))}</h3>
<div class="grid">
<div class="col"><h4>The deduction</h4>
<dl><dt>Rule</dt><dd>{md_inline(D.get("rule"))}</dd><dt>Grader's reason</dt><dd>{md_inline(D.get("reason"))}</dd>
<dt>Fix the student was given</dt><dd>{md_inline(D.get("fix"))}</dd></dl>
{f'<h4>Passage it rests on <span class="muted">{e(D.get("excerpt_ref"))}</span></h4><pre>{e(D.get("excerpt"))}</pre>' if D.get("excerpt") else ""}
{f'<details><summary>Full {e(D.get("category"))} feedback the student read</summary><p>{md_inline(s.get("feedback", {}).get(catkey))}</p></details>' if s.get("feedback", {}).get(catkey) else ""}
</div>
<div class="col"><h4>{e(st["first"])}'s dispute</h4><blockquote>{e(d["why"])}</blockquote>
<h4>Evidence</h4><div class="ev">{ev}</div>
<div class="tri"><h4>Triage</h4>
{f'<p><b>{KIND_LABEL[kind]}{(" " + str(T["restore"])) if T.get("restore") else ""}.</b> {md_inline(T.get("rec"))}</p>' if T.get("rec") else '<p class="muted">Not triaged yet.</p>'}
{f'<p class="shows"><b>What the evidence shows:</b> {md_inline(T.get("shows"))}</p>' if T.get("shows") else ""}
</div></div></div>
{frames}
<div class="cmds">{btns}<a class="muted" href="file://{e(d["dir"])}" target="_blank">evidence folder</a></div>
</article>'''


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dispute Triage</title>
<style>
:root{--bg:#fbfaf8;--panel:#fff;--ink:#1d1d1f;--muted:#6b6f76;--line:#e4e2dd;--navy:#002e5d;--soft:#f3f1ec;
--restore:#1f7a4d;--restore-bg:#e3f3ea;--keep:#5b6270;--keep-bg:#eceef1;--scott:#9a5b00;--scott-bg:#fbefd9;--sel:#e8eef6}
@media (prefers-color-scheme:dark){:root{--bg:#141518;--panel:#1c1e22;--ink:#e8e8ea;--muted:#9aa0a8;--line:#2e3137;--navy:#8fb3e0;--soft:#23262b;
--restore:#6fd3a0;--restore-bg:#173528;--keep:#b5bcc8;--keep-bg:#2a2e35;--scott:#f0b45c;--scott-bg:#3a2b12;--sel:#22314a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14.5px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
a{color:var(--navy)}code{background:var(--soft);padding:0 4px;border-radius:4px;font-size:.92em}
.top{position:sticky;top:0;z-index:5;background:var(--panel);border-bottom:2px solid var(--navy);padding:10px 16px;display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.top h1{font-size:17px;margin:0 12px 0 0}.top .muted{margin-right:auto}
input[type=search]{padding:6px 10px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--ink);min-width:200px}
.f{border:1px solid var(--line);background:var(--bg);color:var(--ink);border-radius:999px;padding:4px 11px;cursor:pointer;font-size:13px}
.f.on{background:var(--navy);color:var(--panel);border-color:var(--navy)}
.wrap{display:grid;grid-template-columns:300px 1fr;min-height:calc(100vh - 54px)}
.rail{border-right:1px solid var(--line);overflow:auto;max-height:calc(100vh - 54px);position:sticky;top:54px;background:var(--panel)}
.ri{display:block;width:100%;text-align:left;border:0;border-bottom:1px solid var(--line);background:none;color:inherit;padding:10px 14px;cursor:pointer;font:inherit}
.ri:hover{background:var(--soft)}.ri.on{background:var(--sel);box-shadow:inset 3px 0 0 var(--navy)}
.rn{display:block;font-weight:600}.rm{display:block;font-size:12.5px;color:var(--muted)}.rc{display:flex;flex-wrap:wrap;gap:4px;margin-top:5px}
.pill{display:inline-block;font-size:12px;padding:1px 8px;border-radius:999px;background:var(--keep-bg);color:var(--keep);white-space:nowrap}
.pill.restore{background:var(--restore-bg);color:var(--restore)}.pill.scott{background:var(--scott-bg);color:var(--scott)}.pill.keep{background:var(--keep-bg);color:var(--keep)}
.pill.msg{background:var(--sel);color:var(--navy)}.pill.pts{background:var(--soft);color:var(--ink)}
main{padding:18px 22px;max-width:1150px}.panel{display:none}.panel.on{display:block}
.sh{display:flex;justify-content:space-between;gap:12px;align-items:flex-end;border-bottom:1px solid var(--line);padding-bottom:10px;margin-bottom:12px;flex-wrap:wrap}
.sh h2{margin:0;font-size:22px}.ph{font-size:20px}.muted{color:var(--muted)}
.sprints{display:grid;gap:8px;margin-bottom:14px}.sprint{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:8px 12px;display:flex;flex-wrap:wrap;gap:6px 18px;align-items:center}
.sl{font-weight:700;color:var(--navy)}.scores{display:flex;flex-wrap:wrap;gap:4px 14px}.links{font-size:13.5px}
.card,.dc{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-bottom:14px}
.dc{border-left:4px solid var(--keep)}.dc.k-restore{border-left-color:var(--restore)}.dc.k-scott{border-left-color:var(--scott)}
.dh{display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;font-size:13px}.tk{font-family:ui-monospace,Menlo,monospace;font-weight:600}
.dc h3{margin:8px 0 10px;font-size:16.5px}h4{margin:10px 0 4px;font-size:12.5px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:18px}dl{margin:0}dt{font-size:12.5px;color:var(--muted);margin-top:6px}dd{margin:0}
pre{white-space:pre-wrap;background:var(--soft);padding:8px 10px;border-radius:6px;font-size:12.5px;margin:4px 0;max-height:260px;overflow:auto}
blockquote{margin:0;padding:8px 12px;background:var(--soft);border-left:3px solid var(--navy);border-radius:4px;white-space:pre-wrap}
.tri{margin-top:10px;padding:8px 12px;border-radius:6px;background:var(--keep-bg)}.k-restore .tri{background:var(--restore-bg)}.k-scott .tri{background:var(--scott-bg)}
.tri p{margin:4px 0}.evimg{max-width:100%;max-height:220px;border:1px solid var(--line);border-radius:4px;margin:4px 4px 0 0}
.frames summary{cursor:pointer;margin-top:10px;color:var(--navy)}.strip{display:flex;gap:8px;overflow-x:auto;padding:8px 0}
.fr{flex:0 0 auto;text-decoration:none;color:var(--muted);font-size:12px;text-align:center}.fr img{display:block;height:130px;border:1px solid var(--line);border-radius:4px}.fr.x img{border:2px solid var(--scott)}
.cmds{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:10px;font-size:13px}
.copy{font-family:ui-monospace,Menlo,monospace;font-size:12px;border:1px solid var(--line);background:var(--bg);color:var(--ink);border-radius:6px;padding:4px 8px;cursor:pointer}
.copy:active{transform:translateY(1px)}.copy.done{background:var(--restore-bg);color:var(--restore);border-color:var(--restore)}
.msg{border-top:1px solid var(--line);padding:8px 0}.msg:first-of-type{border-top:0}.mw{font-size:12.5px;color:var(--muted)}.mt{white-space:pre-wrap}
.hidden{display:none!important}.dc.hide{display:none}
@media (max-width:820px){.wrap{grid-template-columns:1fr}.rail{position:static;max-height:260px}.grid{grid-template-columns:1fr}main{padding:12px 16px}}
</style></head><body>
<div class="top"><h1>Dispute triage</h1><span class="muted">%%SUMMARY%% · built %%BUILT%%</span>
<input type="search" id="q" placeholder="Search name or net ID">
<button class="f" data-kind="scott">Your call</button><button class="f" data-kind="restore">Restore</button><button class="f" data-kind="keep">Keep</button>
%%SPRINTS%%</div>
<div class="wrap"><nav class="rail" id="rail">%%RAIL%%</nav><main id="main">%%PANELS%%</main></div>
<script>
const items=[...document.querySelectorAll('.ri')],panels=[...document.querySelectorAll('.panel')];let kind=null,sprint=null;
function show(i){items.forEach(b=>b.classList.toggle('on',b.dataset.i==i));panels.forEach(p=>p.classList.toggle('on',p.dataset.i==i));
 try{localStorage.setItem('dt-sel',i)}catch(e){};applyCards();window.scrollTo(0,0)}
function applyCards(){document.querySelectorAll('.dc').forEach(c=>c.classList.toggle('hide',(kind&&c.dataset.kind!==kind)||(sprint&&c.dataset.sprint!==sprint)))}
function filter(){const q=document.getElementById('q').value.trim().toLowerCase();
 items.forEach(b=>{const ok=(!q||b.dataset.q.includes(q))&&(!kind||b.dataset.kinds.split(' ').includes(kind))&&(!sprint||b.dataset.sprints.split(' ').includes(sprint));b.classList.toggle('hidden',!ok)});applyCards()}
items.forEach(b=>b.onclick=()=>show(b.dataset.i));
document.getElementById('q').oninput=filter;
document.querySelectorAll('.f').forEach(f=>f.onclick=()=>{if(f.dataset.kind){kind=kind===f.dataset.kind?null:f.dataset.kind;document.querySelectorAll('.f[data-kind]').forEach(x=>x.classList.toggle('on',x.dataset.kind===kind))}
 else{sprint=sprint===f.dataset.sprint?null:f.dataset.sprint;document.querySelectorAll('.f[data-sprint]').forEach(x=>x.classList.toggle('on',x.dataset.sprint===sprint))}filter()});
document.querySelectorAll('.copy').forEach(b=>b.onclick=async()=>{const t=b.dataset.copy,l=b.textContent;try{await navigator.clipboard.writeText(t)}catch(e){const a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();document.execCommand('copy');a.remove()}
 b.classList.add('done');b.textContent='Copied';setTimeout(()=>{b.classList.remove('done');b.textContent=l},1200)});
document.addEventListener('keydown',ev=>{if(ev.target.tagName==='INPUT')return;const vis=items.filter(b=>!b.classList.contains('hidden'));const cur=vis.findIndex(b=>b.classList.contains('on'));
 if(ev.key==='j'&&cur<vis.length-1)show(vis[cur+1].dataset.i);if(ev.key==='k'&&cur>0)show(vis[cur-1].dataset.i)});
let start=items[0]&&items[0].dataset.i;try{const s=localStorage.getItem('dt-sel');if(s&&items.some(b=>b.dataset.i==s))start=s}catch(e){}
if(start!==undefined)show(start);
</script></body></html>"""

if __name__ == "__main__":
    main()
