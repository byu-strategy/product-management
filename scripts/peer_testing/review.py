"""Scott's review page and grades.csv for Peer Product Testing, from packets.py and grade.py output.

    python3 $S/peer_testing/review.py      # writes review.html and grades.csv in grading/peer-testing/

review.html is local only (student data): open it in a browser, never publish it. grades.csv has an
empty `approved` column; nothing goes to Canvas until Scott marks rows and a post step reads them.
"""
import csv, html, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from peer_testing.packets import OUT  # noqa: E402

E = html.escape


def mmss(s):
    return f"{int(s) // 60}:{int(s) % 60:02d}" if s else ""


def main():
    remaining = "--remaining" in sys.argv  # leave out students already posted to Canvas (posted.csv)
    status = json.loads((OUT / "_status.json").read_text())
    if remaining and (OUT / "posted.csv").exists():
        posted = {r["net_id"] for r in csv.DictReader(open(OUT / "posted.csv"))}
        status = [s for s in status if s["net_id"] not in posted and s["state"] != "auditor"]
    rows = []
    for st in sorted(status, key=lambda r: r["name"]):
        n = st["net_id"]
        pf, rf = OUT / f"{n}.json", OUT / f"results/{n}.json"
        p = json.loads(pf.read_text()) if pf.exists() else None
        r = json.loads(rf.read_text()) if rf.exists() else None
        rows.append((st, p, r))
    with open(OUT / ("grades-remaining.csv" if remaining else "grades.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["net_id", "name", "state", "score", "confidence", "late", "hours_late", "approved", "feedback"])
        for st, p, r in rows:
            fa = (p or {}).get("facts", {})
            w.writerow([st["net_id"], st["name"], st["state"], r and r.get("score"), r and r.get("confidence"),
                        fa.get("late", ""), fa.get("hours_late", ""), "", r and r.get("feedback")])
    (OUT / ("grades-remaining.csv" if remaining else "grades.csv")).chmod(0o600)

    trs, details = [], []
    for i, (st, p, r) in enumerate(rows):
        fa = (p or {}).get("facts", {})
        ap = (p or {}).get("assigned_product") or {}
        score = "" if not r else r.get("score")
        conf = (r or {}).get("confidence", "")
        flags = (r or {}).get("flags") or []
        summ = (r or {}).get("summary") or {}
        state = st["state"] if st["state"] != "submitted" else ("graded" if r else "not graded yet")
        trs.append(
            f'<tr data-i="{i}" data-state="{E(state)}" data-conf="{E(conf)}" data-late="{int(bool(fa.get("late")))}" '
            f'data-flag="{int(bool(flags))}"><td>{E(st["name"])}</td><td>{E(ap.get("builder") or "")}</td>'
            f'<td data-v="{score if score != "" else -1}">{score}</td><td>{E(conf)}</td>'
            f'<td>{E((r or {}).get("exploration", {}).get("rating", ""))}</td>'
            f'<td>{E((r or {}).get("think_aloud", {}).get("rating", ""))}</td>'
            f'<td>{summ.get("worked", "")}/{summ.get("improve", "")}{"/yes" if summ.get("would_use") else "/no" if summ else ""}</td>'
            f'<td>{E(summ.get("where", ""))}</td><td>{E((r or {}).get("product_match", ""))}</td>'
            f'<td data-v="{fa.get("video_seconds") or 0}">{mmss(fa.get("video_seconds"))}</td>'
            f'<td>{"late " + str(fa.get("hours_late")) + "h" if fa.get("late") else ""}</td>'
            f'<td>{len(flags) or ""}</td><td>{E(state)}</td></tr>')
        if not p:
            details.append(f'<div class="d" id="d{i}"><h2>{E(st["name"])}</h2><p>{E(st["state"])}. Due {E(st["due"][:16])}. '
                           f'{"In the pairing list." if st["in_ring"] else "Not in the pairing list (no Product URL turned in)."}</p></div>')
            continue
        v = p["video"]
        vids = [f'<a href="{E(v.get("url") or "")}" target="_blank">{E(v.get("title") or v.get("url") or "")}</a> ({mmss(v.get("seconds"))})']
        vids += [f'<a href="{E(x.get("url"))}" target="_blank">second video: {E(x.get("title") or "")}</a> ({mmss(x.get("seconds"))})'
                 for x in p.get("second_videos") or []]
        com = "".join(f'<blockquote>{E(c["text"])}</blockquote>' for c in p.get("student_comments") or [])
        body = ""
        if r:
            body = (f'<p class="score">{r.get("score")} <span>{E(r.get("band", ""))} | confidence {E(conf)}</span></p>'
                    + "".join(f'<h3>{k.replace("_", " ").title()}: {E(r.get(k, {}).get("rating", ""))}</h3><p>{E(r.get(k, {}).get("evidence", ""))}</p>'
                              for k in ("exploration", "think_aloud"))
                    + f'<h3>Summary: {summ.get("worked")} worked, {summ.get("improve")} improve, would use {summ.get("would_use")} ({E(summ.get("where", ""))})</h3>'
                      f'<p>{E(summ.get("evidence", ""))}</p>'
                    + f'<h3>Product match: {E(r.get("product_match", ""))}</h3><p>{E(r.get("product_match_evidence", ""))}</p>'
                    + (f'<h3>Flags</h3><ul>{"".join("<li>" + E(x) + "</li>" for x in flags)}</ul>' if flags else "")
                    + f'<h3>Instructor notes</h3><p>{E(r.get("instructor_notes", ""))}</p>'
                    + f'<h3>Student feedback</h3><p class="fb">{E(r.get("feedback", ""))}</p>')
        frames = "".join(f'<img src="frames/{Path(fr["path"]).name}" title="{mmss(fr["at_seconds"])}">'
                         for fr in v.get("frames") or [])
        details.append(
            f'<div class="d" id="d{i}"><h2>{E(st["name"])} <small>{E(st["net_id"])}</small></h2>'
            f'<p>Tested <b>{E(ap.get("builder") or "?")}</b>\'s product. Access given: {E((ap.get("access_given") or "")[:300])}</p>'
            f'<p>Submitted {E(fa.get("submitted_at", "")[:16])}{" (late, " + str(fa.get("hours_late")) + " h)" if fa.get("late") else ""}. '
            f'{" | ".join(vids)}</p>{"<h3>Student comments on Canvas</h3>" + com if com else ""}{body}'
            f'<div class="frames">{frames}</div>'
            f'<details><summary>Transcript</summary><p>{E(v.get("transcript") or "(none)")}</p>'
            + "".join(f'<p><b>Second video:</b> {E(x.get("transcript") or "(none)")}</p>' for x in p.get("second_videos") or [])
            + '</details></div>')

    graded = [r for _, _, r in rows if r]
    from collections import Counter
    dist = Counter(r["score"] for r in graded)
    head = (("Still to review (the 60 at 50 are posted, hidden). " if remaining else "") +
            f'{len(graded)} graded of {sum(1 for s, _, _ in rows if s["state"] == "submitted")} submitted. '
            f'Missing: {", ".join(s["name"] for s, _, _ in rows if s["state"] == "missing") or "none"}. '
            f'Not yet due (extended to Dec 12): {", ".join(s["name"] for s, _, _ in rows if s["state"] == "not yet due") or "none"}. '
            f'Scores: {", ".join(f"{k}: {dist[k]}" for k in sorted(dist, reverse=True))}.')
    page = f"""<!doctype html><html><head><meta charset="utf-8"><title>Peer Product Testing review</title><style>
body{{font:14px/1.45 -apple-system,system-ui,sans-serif;margin:0;color:#1a1a1a}}
header{{padding:12px 20px;background:#002e5d;color:#fff}} header p{{margin:4px 0 0;opacity:.9}}
.wrap{{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);height:calc(100vh - 78px)}}
.list{{overflow:auto;border-right:1px solid #ddd}} .bar{{position:sticky;top:0;background:#f6f6f6;padding:8px;display:flex;gap:8px;align-items:center;z-index:2;flex-wrap:wrap}}
table{{border-collapse:collapse;width:100%}} th{{position:sticky;top:44px;background:#eee;cursor:pointer;text-align:left;padding:5px;font-size:12px;white-space:nowrap}}
td{{padding:5px;border-bottom:1px solid #eee;font-size:13px}} tr:hover{{background:#f2f7fc;cursor:pointer}} tr.sel{{background:#dbe9f7}}
.detail{{overflow:auto;padding:0 20px 40px}} .d{{display:none}} .d.on{{display:block}}
.score{{font-size:28px;font-weight:600;margin:6px 0}} .score span{{font-size:13px;font-weight:400;color:#555}}
.fb{{background:#f4f8ee;padding:8px;border-left:3px solid #5a8f29}} blockquote{{margin:4px 0;padding:6px 10px;background:#f6f6f6;white-space:pre-wrap}}
.frames{{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;margin:10px 0}} .frames img{{width:100%;cursor:zoom-in}}
h3{{font-size:13px;margin:12px 0 2px}}</style></head><body>
<header><b>MSB 341 Peer Product Testing</b> (50 points, due Mon Dec 7)<p>{E(head)}</p></header>
<div class="wrap"><div class="list"><div class="bar"><input id="q" placeholder="Search name or builder" size="24">
<select id="f"><option value="">All</option><option value="low">Confidence low</option><option value="under">Under 50</option>
<option value="flag">Has flags</option><option value="late">Late</option><option value="nograde">Not graded / missing</option></select>
<span id="count"></span></div><table><thead><tr><th>Student</th><th>Tested</th><th>Score</th><th>Conf.</th><th>Explore</th>
<th>Think-aloud</th><th>Summary</th><th>Where</th><th>Match</th><th>Length</th><th>Late</th><th>Flags</th><th>State</th></tr></thead>
<tbody>{"".join(trs)}</tbody></table></div><div class="detail">{"".join(details)}</div></div>
<script>
const rows=[...document.querySelectorAll('tbody tr')];
function show(i){{document.querySelectorAll('.d').forEach(d=>d.classList.remove('on'));rows.forEach(r=>r.classList.remove('sel'));
document.getElementById('d'+i).classList.add('on');rows.find(r=>r.dataset.i==i).classList.add('sel');}}
rows.forEach(r=>r.onclick=()=>show(r.dataset.i));
function filt(){{const q=document.getElementById('q').value.toLowerCase(),f=document.getElementById('f').value;let n=0;
rows.forEach(r=>{{const s=r.children[2].dataset.v;let ok=r.textContent.toLowerCase().includes(q);
if(f=='low')ok=ok&&r.dataset.conf=='low';if(f=='under')ok=ok&&s>=0&&s<50;if(f=='flag')ok=ok&&r.dataset.flag=='1';
if(f=='late')ok=ok&&r.dataset.late=='1';if(f=='nograde')ok=ok&&r.dataset.state!='graded';r.style.display=ok?'':'none';n+=ok}});
document.getElementById('count').textContent=n+' of '+rows.length+' students';}}
document.getElementById('q').oninput=filt;document.getElementById('f').onchange=filt;
document.querySelectorAll('th').forEach((th,c)=>{{let asc=true;th.onclick=()=>{{const tb=th.closest('table').tBodies[0];
rows.sort((a,b)=>{{const x=a.children[c],y=b.children[c];const vx=x.dataset.v??x.textContent,vy=y.dataset.v??y.textContent;
const d=(isNaN(vx)||isNaN(vy))?vx.localeCompare(vy):vx-vy;return asc?d:-d}});asc=!asc;rows.forEach(r=>tb.appendChild(r));}}}});
document.querySelectorAll('.frames img').forEach(im=>im.onclick=()=>window.open(im.src));
filt();if(rows.length)show(rows[0].dataset.i);
</script></body></html>"""
    out = OUT / ("review-remaining.html" if remaining else "review.html")
    out.write_text(page)
    out.chmod(0o600)
    print(out)
    print(head)


if __name__ == "__main__":
    main()
