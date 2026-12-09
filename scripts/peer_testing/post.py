"""Post Peer Product Testing grades to Canvas, hidden until Scott clicks Post in the Gradebook.

    python3 $S/peer_testing/post.py --only-score 50            # dry run: what would post
    python3 $S/peer_testing/post.py --only-score 50 --send     # post score + feedback comment

Switches the assignment to manual posting first, so nothing is visible to students. Each post is read back
and logged in grading/peer-testing/posted.csv; a student already logged is skipped, so reruns never add a
second comment.
"""
import argparse, csv, json, sys, datetime as dt
from pathlib import Path
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from peer_testing.packets import OUT, COURSE_ID, ASSIGNMENT, load_config  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only-score", type=float)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--send", action="store_true")
    a = ap.parse_args()
    cfg = load_config()
    base = cfg["url"].rstrip("/")
    api = base if base.endswith("/api/v1") else base + "/api/v1"
    H = {"Authorization": f"Bearer {cfg['token']}"}
    A = f"{api}/courses/{COURSE_ID}/assignments/{ASSIGNMENT}"
    status = {r["net_id"]: r for r in json.loads((OUT / "_status.json").read_text())}
    log = OUT / "posted.csv"
    done = {r["net_id"] for r in csv.DictReader(open(log))} if log.exists() else set()
    todo = []
    for f in sorted((OUT / "results").glob("*.json")):
        r = json.loads(f.read_text())
        n = r["net_id"]
        if (a.only and n not in a.only) or (a.only_score is not None and r["score"] != a.only_score) or n in done:
            continue
        todo.append((n, status[n]["user_id"], r["score"], r["feedback"]))
    print(f"{len(todo)} to post; {len(done)} already posted")
    for n, _, s, fb in todo[:3]:
        print(f"  {n} {s}: {fb[:140]}")
    if not a.send or not todo:
        return
    if not requests.get(A, headers=H, timeout=30).json().get("post_manually"):
        requests.post(f"{base.replace('/api/v1', '')}/api/graphql", headers=H, timeout=30,
                      json={"query": 'mutation{setAssignmentPostPolicy(input:{assignmentId:"%s",postManually:true})'
                                     '{postPolicy{postManually}}}' % ASSIGNMENT})
        if not requests.get(A, headers=H, timeout=30).json().get("post_manually"):
            sys.exit("could not switch to manual posting; nothing posted")
        print("switched to manual posting")
    new = not log.exists()
    with open(log, "a", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["net_id", "canvas_user_id", "score", "canvas_score", "points_deducted", "posted_at"])
        for n, uid, s, fb in todo:
            r = requests.put(f"{A}/submissions/{uid}", headers=H, timeout=60,
                             json={"submission": {"posted_grade": s}, "comment": {"text_comment": fb}})
            r.raise_for_status()
            got = requests.get(f"{A}/submissions/{uid}", headers=H, timeout=30).json()
            ded = got.get("points_deducted") or 0
            w.writerow([n, uid, s, got.get("score"), ded, dt.datetime.now().isoformat(timespec="seconds")])
            fh.flush()
            ok = abs((got.get("score") or 0) + ded - s) < 0.01
            print(f"  posted {n:10} {s:g}  canvas reads {got.get('score')}{f' (late policy -{ded:g})' if ded else ''}"
                  f"{'' if ok else '  MISMATCH'}  {'hidden' if not got.get('posted_at') else 'VISIBLE'}")
    log.chmod(0o600)
    print("Hidden until you click Post on the assignment in the Canvas Gradebook.")


if __name__ == "__main__":
    main()
