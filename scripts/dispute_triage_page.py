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
        st["msgs"] = sorted(msgs.get(st["net_id"], []), key=lambda m: str(m["at"]))
    others = {nid: sorted(v, key=lambda m: str(m["at"])) for nid, v in msgs.items() if nid not in students}

    entries = []
    for st in students.values():
        for n in sorted({d["sprint"] for d in st["disputes"]}, reverse=True):
            ds = [d for d in st["disputes"] if d["sprint"] == n]
            f = inject(st, n, ds)
            if f:
                op = [d for d in ds if d["open"]]
                entries.append({"id": f"{st['net_id']}-{n}", "src": str(f.relative_to(G)), "name": st["name"], "net_id": st["net_id"],
                                "sprint": n, "open": len(op), "pts": sum(float(d["ded"].get("points") or 0) for d in op),
                                "restore": sum(d["tri"].get("restore", 0) for d in op),
                                "scott": sum(1 for d in op if d["tri"].get("kind") == "scott"),
                                "msgs": len(st["msgs"]), "score": st["sprints"][n].get("final")})
    if others:
        (G / "disputes-other-messages.html").write_text(others_page(others, roster))
        (G / "disputes-other-messages.html").chmod(0o600)
    OUT.write_text(shell(entries, bool(others), a.sprints))
    OUT.chmod(0o600)
    n_open = sum(x["open"] for x in entries)
    print(f"{n_open} open disputes, {len(entries)} student-sprints; {len(others)} other students wrote in")
    print(OUT)


KIND_LABEL = {"restore": "Restore", "keep": "Keep", "scott": "Your call", "none": "Not triaged"}

# Injected into a copy of the student's report: a dispute shown as the student submitted it, then Scott's note.
CSS = """<style id=dispute-mirror>
.dsent{margin:10px 0 2px 48px;padding:12px 14px;border:1px solid var(--line);border-radius:8px;background:#F5F7FA}
.dsent .dfl{margin-top:8px}.dsent .dfl:first-child{margin-top:0}
.dsent .dans{white-space:pre-wrap;font-size:14px;background:#fff;border:1px solid var(--line);border-radius:8px;padding:8px 10px;margin:2px 0 0}
.dsent .dnone{color:var(--mute);font-size:13px}
.dsent .devimg{max-width:100%;max-height:240px;border:1px solid var(--line);border-radius:6px;margin:6px 6px 0 0}
.dsent .dok{margin:10px 0 0;font-size:13px;color:#44693D}
.dsent .dwhen{font-size:12px;color:var(--mute);float:right}
.tnote{margin:8px 0 0 48px}
.tnote summary{cursor:pointer;font-weight:600;color:#7a5a00}
.tnote .trec{font-weight:700}.tnote .trec.restore{color:#2f6b2a}.tnote .trec.scott{color:#9a5b00}.tnote .trec.keep{color:#4a5262}
.tnote .tfr{display:flex;gap:6px;overflow-x:auto;padding:6px 0}.tnote .tfr a{flex:0 0 auto;font-size:11.5px;color:var(--mute);text-decoration:none;text-align:center}
.tnote .tfr img{display:block;height:110px;border:1px solid var(--line);border-radius:4px}.tnote .tfr a.x img{border:2px solid #d28a00}
.tnote .cmds{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.tnote .copy{font-family:ui-monospace,Menlo,monospace;font-size:12px;border:1px solid #CCCCCC;background:#fff;border-radius:6px;padding:3px 8px;cursor:pointer;color:var(--navy)}
.tnote .copy.done{background:#e8f2e5;color:#2f6b2a;border-color:#2f6b2a}
.mbar{max-width:var(--maxw,980px);margin:12px auto;padding:10px 14px;background:#fff8e1;border:1px solid #f0d98a;border-radius:8px;font-size:13.5px}
.mbar .mw{font-size:12px;color:#7a5a00}.mbar .mt{white-space:pre-wrap;margin:2px 0 8px}
body.hide-notes .tnote,body.hide-notes .mbar{display:none}
</style>"""

JS = """<script>
document.querySelectorAll('.tnote .copy').forEach(b=>b.addEventListener('click',async()=>{const t=b.dataset.copy,l=b.textContent;
 try{await navigator.clipboard.writeText(t)}catch(_){const a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();document.execCommand('copy');a.remove()}
 b.classList.add('done');b.textContent='Copied';setTimeout(()=>{b.classList.remove('done');b.textContent=l},1200)}));
window.addEventListener('message',ev=>{if(ev.data&&ev.data.notes!==undefined)document.body.classList.toggle('hide-notes',!ev.data.notes)});
addEventListener('load',()=>{const d=document.querySelector('.dsent');if(!d)return;let p=d.parentElement;while(p){if(p.tagName==='DETAILS')p.open=true;p=p.parentElement}
 const t=document.getElementById('deds')||d;setTimeout(()=>t.scrollIntoView({block:'start'}),60)});
</script>"""


def ev_html(evidence):
    out = ""
    for x in evidence:
        loc, name, mime = x.get("local") or "", x.get("name") or x.get("url") or x.get("kind") or "", x.get("mime") or ""
        if loc and mime.startswith("image/"):
            out += f'<a href="file://{e(loc)}" target=_blank><img class=devimg src="file://{e(loc)}" alt="{e(name)}"></a>'
        elif loc:
            out += f'<div><a href="file://{e(loc)}" target=_blank>{e(name)}</a></div>'
        elif x.get("url"):
            out += f'<div><a href="{e(x["url"])}" target=_blank rel=noopener>{e(x["url"])}</a></div>'
        elif x.get("text"):
            out += f'<div class=dans>{e(x["text"])}</div>'
        else:
            out += f'<div>{e(json.dumps(x)[:400])}</div>'
    return out


def sent_block(d):
    """The dispute as the student submitted it, in the report's own dispute-drawer layout."""
    links = [x for x in d["evidence"] if x.get("kind") == "link" or (x.get("url") and not x.get("local"))]
    notes = [x for x in d["evidence"] if x.get("kind") == "note"]
    files = [x for x in d["evidence"] if x not in links and x not in notes]
    return (f'<div class=dsent><span class=dwhen>Sent {fmt_time(d["created"])}</span>'
            f'<div class=dfl>Why are you disputing this?</div><div class=dans>{e(d["why"])}</div>'
            f'<div class=dfl>Evidence</div>'
            + (f'<div class=dfs>Links</div>{ev_html(links)}' if links else "")
            + (f'<div class=dfs>Anything else</div>{ev_html(notes)}' if notes else "")
            + (f'<div class=dfs>Screenshots or PDFs</div>{ev_html(files)}' if files else "")
            + ("" if d["evidence"] else '<div class=dnones><span class=dnone>None attached</span></div>')
            + '<p class=dok>Dispute sent. Professor Murff reviews it and replies by email.</p></div>')


def note_block(d, frames):
    """Scott's layer: the grader's reason and passage, the triage, frames near the times named, the commands."""
    D, T = d["ded"], d["tri"]
    kind = T.get("kind", "none")
    rec = KIND_LABEL[kind] + (f' {T["restore"]}' if T.get("restore") else "") + (" (lean)" if T.get("lean") else "")
    text = " ".join(str(v) for v in (D.get("excerpt_ref"), D.get("reason"), d.get("why"), T.get("shows")))
    times = [int(m.group(1)) * 60 + int(m.group(2)) for m in re.finditer(r"\b(\d):(\d\d)\b", text)]
    near = [f for f in frames if f["at"] is not None and times and any(abs(f["at"] - t) <= 20 for t in times)]
    if not near and (D.get("category") or "").lower() == "demo":
        near = frames
    strip = "".join(f'<a href="file://{e(f["src"])}" target=_blank{" class=x" if f.get("extra") else ""}><img src="file://{e(f["src"])}" loading=lazy>'
                    f'{mmss(f["at"]) if f["at"] is not None else ""}{" re-pulled" if f.get("extra") else ""}</a>' for f in near)
    t, pts = d["ticket"], D.get("points")
    cmds = [f"/resolve-dispute {t} keep"]
    if T.get("restore"):
        cmds.insert(0, f"/resolve-dispute {t} restore {T['restore']}")
    if pts and T.get("restore") != int(float(pts)):
        cmds.append(f"/resolve-dispute {t} restore {int(float(pts))}")
    return (f'<details class="inote tnote" open><summary>Triage: <span class="trec {kind}">{e(rec)}</span> '
            f'<span class=instag>instructor only</span> <code>{e(t)}</code></summary>'
            # The summary already names the recommendation; print the triage text only when it says more.
            + (f'<p>{md_inline(T.get("rec"))}</p>' if T.get("rec") and not re.fullmatch(r"(?i)\s*(keep|restore\s*\d*|scott)\.?\s*", T["rec"])
               else "" if T.get("rec") else "<p>Not triaged yet.</p>")
            + (f'<p><b>What the evidence shows:</b> {md_inline(T.get("shows"))}</p>' if T.get("shows") else "")
            + f'<p class=rule>Rubric: &ldquo;{md_inline(D.get("rule"))}&rdquo;</p><p><b>Grader&rsquo;s reason:</b> {md_inline(D.get("reason"))}</p>'
            + (f'<p class=qm>{e(D.get("excerpt_ref"))}</p><pre class=dex>{e(D.get("excerpt"))}</pre>' if D.get("excerpt") else "")
            + (f'<div class=tfr>{strip}</div>' if strip else "")
            + '<div class=cmds>' + "".join(f'<button type=button class=copy data-copy="{e(c)}">{e(c)}</button>' for c in cmds)
            + f'<a class=qm href="file://{e(d["dir"])}" target=_blank>evidence folder</a></div></details>')


def inject(st, n, ds):
    """Write feedback/<net_id>-dispute.html: a copy of the student's own report with each dispute shown under
    its deduction as submitted. The student and instructor copies are never touched."""
    src = G / f"sprint-{n}/feedback/{st['net_id']}.html"
    if not src.exists():
        print("no report for", st["net_id"], "sprint", n)
        return None
    h = src.read_text()
    # Read-only mirror: no live calls to the dispute or rating API, no student dispute forms.
    h = re.sub(r'(<div class=deds id=deds) data-api="[^"]*" data-token="[^"]*"', r"\1", h)
    h = re.sub(r"<form class=dform .*?</form>", "", h, flags=re.S)
    frames = st["sprints"][n]["frames"]
    for d in ds:
        k = d["ded"].get("ded_key")
        m = re.search(rf'<div class=ded id=ded-{re.escape(k)}>', h)
        if not m:
            print("deduction not found in report:", st["net_id"], n, k)
            continue
        # The row's action: the Dispute button becomes the state the student sees after sending.
        row_end = h.index("</div>", h.index("<div class=dh>", m.end()))
        row = h[m.end():row_end]
        row2 = re.sub(r"<a class=dbtn[^>]*>Dispute</a>", "<span class=dst>Disputed</span>", row)
        h = h[:m.end()] + row2 + h[row_end:]
        # Insert after the row's explanation (.dx), before any following note.
        dx = h.find("<div class=dx>", m.end())
        dx_end = h.find("</div>", dx) + len("</div>")
        h = h[:dx_end] + sent_block(d) + note_block(d, frames) + h[dx_end:]
    mb = ""
    if st["msgs"]:
        mb = ('<div class=mbar><b>What ' + e(st["first"]) + ' wrote</b> <span class=instag>instructor only</span>'
              + "".join(f'<div class=mw>{e(x["where"])} · {fmt_time(x["at"])}</div><div class=mt>{e(x["text"])}</div>' for x in st["msgs"]) + "</div>")
    h = h.replace("</head>", CSS + "</head>", 1)
    h = re.sub(r"(<body[^>]*>)", lambda mm: mm.group(1) + mb, h, count=1)
    h = h.replace("</body>", JS + "</body>", 1)
    out = G / f"sprint-{n}/feedback/{st['net_id']}-dispute.html"
    out.write_text(h)
    out.chmod(0o600)
    return out


def others_page(others, roster):
    body = "".join(f'<section><h2>{e(roster.get(nid, {}).get("name") or nid)} <small>{e(nid)}</small></h2>'
                   + "".join(f'<p class=mw>{e(m["where"])} · {fmt_time(m["at"])}</p><p class=mt>{e(m["text"])}</p>' for m in v)
                   + "</section>" for nid, v in others.items())
    return ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Other Messages</title>"
            "<style>body{font:15px/1.5 -apple-system,sans-serif;max-width:860px;margin:24px auto;padding:0 16px;color:#141414;background:#fff}"
            "h2{font-size:17px;color:#002E5D;border-top:1px solid #e5e5e5;padding-top:12px}small{color:#666;font-weight:400}.mw{color:#666;font-size:12.5px;margin:8px 0 0}.mt{white-space:pre-wrap;margin:2px 0}</style>"
            "<h1 style='font-size:20px'>Messages from students with no open dispute</h1>" + body)


def shell(entries, has_others, sprints):
    """The rail of disputing students beside each one's mirrored report, like review.html."""
    entries.sort(key=lambda x: (-x["scott"], -x["restore"], x["sprint"], -x["pts"], x["name"] or ""))
    data = json.dumps(entries).replace("</", "<\\/")
    tot = (f'{sum(x["open"] for x in entries)} open · {sum(x["pts"] for x in entries):g} pts at stake · '
           f'recommend +{sum(x["restore"] for x in entries)} · {sum(x["scott"] for x in entries)} your call')
    sbtn = "".join(f'<button type=button class=f data-s="{n}">Sprint {n}</button>' for n in sorted(sprints))
    other = '<a class=oth href="disputes-other-messages.html" target=_blank>Other messages</a>' if has_others else ""
    return SHELL.replace("%%DATA%%", data).replace("%%TOT%%", tot).replace("%%SBTN%%", sbtn).replace("%%OTHER%%", other).replace(
        "%%BUILT%%", datetime.now().strftime("%a %b %-d, %-I:%M %p"))


SHELL = r"""<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Dispute Triage</title>
<style>
:root{--navy:#002E5D;--royal:#003DA5;--ink:#141414;--mute:#666;--line:#E5E5E5;--bg:#fff;--soft:#F5F7FA}
*{box-sizing:border-box}html,body{height:100%;margin:0}body{font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:var(--ink);background:var(--bg);display:flex}
aside{width:300px;flex:0 0 300px;border-right:1px solid var(--line);display:flex;flex-direction:column;height:100%}
.hd{padding:12px 14px;border-bottom:2px solid var(--navy)}.hd h1{font-size:16px;margin:0 0 2px;color:var(--navy)}.hd .sub{font-size:12px;color:var(--mute)}
.ctl{padding:8px 14px;display:flex;flex-wrap:wrap;gap:6px;border-bottom:1px solid var(--line)}
#q{width:100%;padding:6px 9px;border:1px solid var(--line);border-radius:6px;font:inherit}
.f{font-size:12px;border:1px solid var(--line);background:#fff;border-radius:999px;padding:2px 10px;cursor:pointer}.f.on{background:var(--navy);color:#fff;border-color:var(--navy)}
#list{list-style:none;margin:0;padding:0;overflow:auto;flex:1}
#list a{display:block;padding:9px 14px;border-bottom:1px solid var(--line);color:inherit;text-decoration:none}#list a:hover{background:var(--soft)}
#list a.on{background:#E8EEF6;box-shadow:inset 3px 0 0 var(--navy)}
.nm{font-weight:600}.mt{font-size:12px;color:var(--mute)}.tags{display:flex;flex-wrap:wrap;gap:4px;margin-top:4px}
.tag{font-size:11.5px;padding:0 7px;border-radius:999px;background:#EEF0F3;color:#4a5262}.tag.r{background:#e8f2e5;color:#2f6b2a}.tag.s{background:#fff1c2;color:#7a5a00}.tag.m{background:#E8EEF6;color:var(--navy)}
.foot{padding:8px 14px;font-size:12px;color:var(--mute);border-top:1px solid var(--line)}.oth{display:block;padding:8px 14px;border-top:1px solid var(--line);color:var(--navy)}
main{flex:1;display:flex;flex-direction:column;min-width:0;height:100%}
.bar{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:8px 14px;border-bottom:1px solid var(--line);font-size:13.5px;flex-wrap:wrap}
.bar button{font:inherit;font-size:12.5px;border:1px solid var(--line);background:#fff;border-radius:6px;padding:3px 10px;cursor:pointer}.bar button:disabled{opacity:.4}
iframe{border:0;flex:1;width:100%}
@media (max-width:820px){body{flex-direction:column}aside{width:100%;flex:0 0 auto;height:auto;max-height:45vh}main{height:auto;min-height:70vh}}
</style></head><body>
<aside><div class=hd><h1>Dispute triage</h1><div class=sub>%%TOT%% · built %%BUILT%%</div></div>
<div class=ctl><input id=q type=search placeholder="Search name or net ID">
<button type=button class=f data-k=scott>Your call</button><button type=button class=f data-k=restore>Restore</button>%%SBTN%%</div>
<ol id=list></ol>%%OTHER%%<div class=foot><span id=count></span> · j and k move between students</div></aside>
<main><div class=bar><span id=who></span><span><label><input type=checkbox id=notes checked> My notes</label>
<button type=button id=prev>Previous</button> <button type=button id=next>Next</button> <a id=open target=_blank>Open on its own</a></span></div>
<iframe id=frame title="Student report with disputes"></iframe></main>
<script>
const P=%%DATA%%;let k=null,s=null,cur=null;
const list=document.getElementById('list'),frame=document.getElementById('frame'),q=document.getElementById('q'),notes=document.getElementById('notes');
const store={get:x=>{try{return localStorage.getItem(x)}catch(_){return null}},set:(x,v)=>{try{localStorage.setItem(x,v)}catch(_){}}};
const shown=()=>P.filter(p=>(!k||(k==='scott'?p.scott:p.restore))&&(!s||String(p.sprint)===s)&&(p.name+' '+p.net_id).toLowerCase().includes(q.value.trim().toLowerCase()));
function draw(){const xs=shown();list.innerHTML='';
 xs.forEach(p=>{const li=document.createElement('li'),a=document.createElement('a');a.href='#'+p.id;a.dataset.id=p.id;if(p.id===cur)a.className='on';
  a.innerHTML=`<div class=nm></div><div class=mt>${p.net_id} · Sprint ${p.sprint} · posted ${p.score??'?'}/40</div><div class=tags>`
   +`<span class=tag>${p.open} disputed · ${p.pts} pts</span>`+(p.restore?`<span class="tag r">+${p.restore}</span>`:'')
   +(p.scott?`<span class="tag s">${p.scott} your call</span>`:'')+(p.msgs?`<span class="tag m">${p.msgs} msg</span>`:'')+'</div>';
  a.querySelector('.nm').textContent=p.name;a.onclick=ev=>{ev.preventDefault();pick(p.id)};li.append(a);list.append(li)});
 document.getElementById('count').textContent=xs.length+' shown';nav()}
function pick(id){const p=P.find(x=>x.id===id);if(!p)return;cur=id;store.set('dtri',id);history.replaceState(null,'','#'+id);
 frame.src=p.src;document.getElementById('open').href=p.src;
 const w=document.getElementById('who');w.innerHTML='';const b=document.createElement('b');b.textContent=p.name;w.append(b,` · Sprint ${p.sprint} · ${p.open} disputed`);
 list.querySelectorAll('a').forEach(a=>a.classList.toggle('on',a.dataset.id===id));const on=list.querySelector('a.on');on&&on.scrollIntoView({block:'nearest'});nav()}
function step(d){const xs=shown(),i=xs.findIndex(p=>p.id===cur);if(xs[i+d])pick(xs[i+d].id)}
function nav(){const xs=shown(),i=xs.findIndex(p=>p.id===cur);document.getElementById('prev').disabled=i<=0;document.getElementById('next').disabled=i<0||i>=xs.length-1}
frame.addEventListener('load',()=>{try{frame.contentWindow.postMessage({notes:notes.checked},'*')}catch(_){}});
notes.onchange=()=>{store.set('dtri-notes',notes.checked?'1':'0');try{frame.contentWindow.postMessage({notes:notes.checked},'*')}catch(_){}};
document.getElementById('prev').onclick=()=>step(-1);document.getElementById('next').onclick=()=>step(1);q.oninput=draw;
document.querySelectorAll('.f').forEach(f=>f.onclick=()=>{if(f.dataset.k){k=k===f.dataset.k?null:f.dataset.k;document.querySelectorAll('.f[data-k]').forEach(x=>x.classList.toggle('on',x.dataset.k===k))}
 else{s=s===f.dataset.s?null:f.dataset.s;document.querySelectorAll('.f[data-s]').forEach(x=>x.classList.toggle('on',x.dataset.s===s))}draw()});
document.addEventListener('keydown',ev=>{if(ev.target.tagName==='INPUT')return;if(ev.key==='j')step(1);if(ev.key==='k')step(-1)});
if(store.get('dtri-notes')==='0')notes.checked=false;
draw();const h=location.hash.slice(1),saved=store.get('dtri');pick((P.find(p=>p.id===h)||P.find(p=>p.id===saved)||shown()[0]||{}).id);
</script></body></html>"""


if __name__ == "__main__":
    main()
