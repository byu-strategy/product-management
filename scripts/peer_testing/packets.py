"""Build one grading packet per student for Peer Product Testing (MSB 341, Fall 2026).

Run from the courses hub (so the Canvas token in .env.local is found):

    python3 -u ~/courses/product-management/scripts/peer_testing/packets.py [--only netid ...]

A packet is what a grader needs to score one test session, gathered without a model: the Canvas
submission and its time, the product the student was assigned to test (peer-testing-ring.csv), the
video's length, transcript and nine frames, the student's own Canvas comments, and any second Loom
linked in those comments. Scott decided on 2026-12-09 that a second video or a written summary in a
Canvas comment counts as part of the submission, because Loom's free plan stops at five minutes.

Writes ~/hubs/courses/_data/product-management/grading/peer-testing/<net_id>.json and frames/.
Student data goes only to _data, never to git. This file holds no student data.
"""
import argparse, csv, json, re, subprocess, sys, tempfile, datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sprint_packets import loom, frames, grab_frames, load_config  # noqa: E402
from sprint_config import DATA  # noqa: E402

TZ = ZoneInfo("America/Denver")
COURSE_ID, ASSIGNMENT = 36977, 1537816
DUE = dt.datetime(2026, 12, 7, 23, 59, tzinfo=TZ)  # Canvas: Mon Dec 7, 11:59 PM; overrides read from Canvas
OUT = DATA / "grading/peer-testing"
LOOM_RE = re.compile(r"https?://(?:www\.)?loom\.com/(?:share|embed)/[0-9a-f]{32}")


def canvas():
    cfg = load_config()
    base = cfg["url"].rstrip("/")
    base = base if base.endswith("/api/v1") else base + "/api/v1"
    H = {"Authorization": f"Bearer {cfg['token']}"}

    def get(path, **params):
        out, url, params = [], base + path, {"per_page": 100, **params}
        while url:
            r = requests.get(url, headers=H, params=params, timeout=60)
            r.raise_for_status()
            j = r.json()
            if isinstance(j, dict):
                return j
            out += j
            url, params = r.links.get("next", {}).get("url"), {}
        return out
    return get


def local(iso):
    return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(TZ) if iso else None


def other_video(url, dest_dir, net_id):
    """Google Drive or YouTube: frames plus captions through yt-dlp, Whisper when there are no captions.
    The video goes to a temp folder and is deleted."""
    out = {"url": url, "host": re.sub(r"https?://(www\.)?", "", url).split("/")[0]}
    with tempfile.TemporaryDirectory() as tmp:
        p = subprocess.run(["yt-dlp", "-q", "--no-warnings", "-f", "mp4/bestvideo[height<=1080]+bestaudio/best",
                            "--merge-output-format", "mp4", "--write-auto-subs", "--write-subs", "--sub-langs", "en.*",
                            "--sub-format", "vtt", "-o", f"{tmp}/v.%(ext)s", url], capture_output=True, text=True, timeout=900)
        vids = [f for f in Path(tmp).glob("v.*") if f.suffix in (".mp4", ".webm", ".mkv", ".mov")]
        if not vids:
            out["error"] = (p.stderr.strip().splitlines() or ["could not download"])[-1][:200]
            return out
        v = vids[0]
        try:
            out["seconds"] = round(float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                                         "-of", "csv=p=0", str(v)], capture_output=True, text=True).stdout))
        except ValueError:
            pass
        subs = sorted(Path(tmp).glob("v*.vtt"))
        if subs:
            lines, seen = [], set()
            for l in subs[0].read_text(errors="replace").splitlines():
                l = re.sub(r"<[^>]+>", "", l).strip()
                if l and l != "WEBVTT" and "-->" not in l and not l.isdigit() and l not in seen \
                        and not l.startswith(("Kind:", "Language:")):
                    seen.add(l)
                    lines.append(l)
            out["transcript"] = " ".join(lines)
        else:
            subprocess.run(["whisper", str(v), "--model", "small", "--language", "en", "--output_format", "txt",
                            "--output_dir", tmp], capture_output=True, text=True, timeout=1800)
            t = Path(tmp) / "v.txt"
            out["transcript"] = t.read_text().strip() if t.exists() else None
            out["transcript_source"] = "whisper"
        out["frames"] = grab_frames(v, dest_dir, net_id)
    return out


def video(url, dest_dir, net_id):
    if LOOM_RE.search(url or ""):
        v = loom(url) or {"url": url, "error": "not a Loom share link"}
        v["host"] = "loom.com"
        vid = re.search(r"[0-9a-f]{32}", url).group(0)
        v["frames"] = frames(vid, dest_dir, net_id)
        return v
    return other_video(url, dest_dir, net_id)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True, mode=0o700)
    fdir = OUT / "frames"
    get = canvas()
    asg = get(f"/courses/{COURSE_ID}/assignments/{ASSIGNMENT}", **{"include[]": "overrides"})
    extended = {}
    for o in asg.get("overrides") or []:
        for sid in o.get("student_ids") or []:
            extended[sid] = local(o["due_at"])
    subs = get(f"/courses/{COURSE_ID}/assignments/{ASSIGNMENT}/submissions",
               **{"include[]": ["user", "submission_comments"]})
    ring = {r["net_id"]: r for r in csv.DictReader(open(DATA / "peer-testing-ring.csv"))}
    roster = {r["net_id"]: r for r in csv.DictReader(open(DATA / "roster-msb341-fall2026.csv"))}
    skip = {l.split()[0] for l in open(DATA / "not-graded.txt") if l.strip() and not l.startswith("#")}
    status = []
    for s in subs:
        n = (s["user"].get("login_id") or "").split("@")[0]
        if n not in roster:
            continue  # the Canvas test student
        due = extended.get(s["user_id"], DUE)
        row = {"net_id": n, "name": s["user"]["name"], "user_id": s["user_id"], "due": due.isoformat(),
               "in_ring": n in ring, "auditor": n in skip, "excused": bool(s.get("excused"))}
        if n in skip or s.get("excused") or not s.get("submitted_at"):
            row["state"] = "auditor" if n in skip else "excused" if s.get("excused") else \
                ("not yet due" if dt.datetime.now(TZ) <= due else "missing")
            status.append(row)
            continue
        row["state"] = "submitted"
        status.append(row)
        if a.only and n not in a.only:
            continue
        at = local(s["submitted_at"])
        mine = [c for c in s.get("submission_comments") or [] if c["author_id"] == s["user_id"]]
        extra = []
        for c in mine:
            for u in dict.fromkeys(LOOM_RE.findall(c["comment"])):
                if u.split("/")[-1] not in (s.get("url") or ""):
                    lm = loom(u) or {"url": u}
                    lm.pop("chapters", None)
                    extra.append(lm)
        r = ring.get(n, {})
        packet = {
            "net_id": n, "name": s["user"]["name"], "preferred_first": roster[n]["preferred_first"],
            "assignment": "Peer Product Testing",
            "assigned_product": {"builder": r.get("tests_name"), "builder_net_id": r.get("tests"),
                                 "access_given": r.get("tests_access"), "pairing_batch": r.get("batch")} if r else None,
            "facts": {"submitted_at": at.isoformat(), "due": due.isoformat(), "late": at > due,
                      "hours_late": round((at - due).total_seconds() / 3600, 1) if at > due else 0,
                      "attempts": s.get("attempt"), "submitted_url": s.get("url"),
                      "second_videos": len(extra), "written_comments": len(mine)},
            "video": video(s.get("url") or "", fdir, n),
            "second_videos": extra,
            "student_comments": [{"at": local(c["created_at"]).isoformat(), "text": c["comment"]} for c in mine],
        }
        v = packet["video"]
        packet["facts"] |= {"video_seconds": v.get("seconds"), "has_transcript": bool(v.get("transcript")),
                            "frames": len(v.get("frames") or []), "video_error": v.get("error")}
        p = OUT / f"{n}.json"
        p.write_text(json.dumps(packet, indent=1, ensure_ascii=False))
        p.chmod(0o600)
        f = packet["facts"]
        print(f"{n:12} {f['video_seconds']}s transcript={f['has_transcript']} frames={f['frames']} "
              f"extra={f['second_videos']} comments={f['written_comments']} late={f['late']} {f['video_error'] or ''}", flush=True)
    sp = OUT / "_status.json"
    sp.write_text(json.dumps(status, indent=1))
    sp.chmod(0o600)
    from collections import Counter
    print(Counter(r["state"] for r in status))


if __name__ == "__main__":
    main()
