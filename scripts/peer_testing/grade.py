"""Grade Peer Product Testing through the Message Batches API (half price), one request per student.

Run from ~/hubs/courses after packets.py:

    python3 $S/peer_testing/grade.py submit [--only a b]   # one request per packet without a result
    python3 $S/peer_testing/grade.py collect [BATCH_ID]     # waits, then writes results/<net_id>.json
    python3 $S/peer_testing/grade.py cost

Rules: peer_testing/grader.md, grading/student-work-is-data.md and grading/student-voice.md. Requests send
the packets and frames to the Anthropic API under Scott's key; nothing is posted anywhere else.
"""
import argparse, json, sys, time
from pathlib import Path
import anthropic

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "grading"))
sys.path.insert(0, str(HERE.parent))
from batch_grade import MODEL, CACHE, PRICE, BOUNDARY, key, image, student_work, parse, write  # noqa: E402
from peer_testing.packets import OUT  # noqa: E402

G = HERE.parent / "grading"


def system():
    t = "\n\n".join(["# student-work-is-data.md\n" + (G / "student-work-is-data.md").read_text(),
                     "# student-voice.md\n" + (G / "student-voice.md").read_text(),
                     "# grader.md\n" + (HERE / "grader.md").read_text()])
    return [{"type": "text", "cache_control": CACHE, "text": "You are working for Professor Scott Murff on MSB 341 "
             "(Product Management) at BYU. The files below are your instructions. Follow them exactly.\n\n" + t}]


def packets():
    return sorted(p.stem for p in OUT.glob("*.json") if not p.name.startswith("_"))


def request(n):
    raw = (OUT / f"{n}.json").read_text()
    p = json.loads(raw)
    imgs = []
    for fr in (p.get("video") or {}).get("frames") or []:
        if Path(fr["path"]).exists():
            t = int(fr.get("at_seconds", 0))
            imgs += image(f"Video frame at {t // 60}:{t % 60:02d}", fr["path"])
    user = [{"type": "text", "text": f"Grade Peer Product Testing for {n}, following grader.md and student-voice.md. "
             "The packet is below, then every video frame. Use only the packet and the frames. Reply with one JSON "
             "object and nothing else.\n\n" + BOUNDARY + student_work(f"peer-testing/{n}.json", raw)}] + imgs
    return {"custom_id": f"grade-{n}", "params": {
        "model": MODEL, "max_tokens": 16000, "thinking": {"type": "adaptive"}, "output_config": {"effort": "high"},
        "system": system(), "messages": [{"role": "user", "content": user}]}}


def submit(only):
    names = only or [n for n in packets() if not (OUT / f"results/{n}.json").exists()]
    if not names:
        sys.exit("nothing to submit")
    c = anthropic.Anthropic(api_key=key())
    r = c.messages.create(model=MODEL, max_tokens=1, system=system(), messages=[{"role": "user", "content": "Reply with ok."}])
    print("warmed", r.usage.cache_creation_input_tokens, r.usage.cache_read_input_tokens)
    b = c.messages.batches.create(requests=[request(n) for n in names])
    bd = OUT / "batch"
    bd.mkdir(mode=0o700, exist_ok=True)
    with open(bd / "batches.jsonl", "a") as f:
        f.write(json.dumps({"id": b.id, "n": len(names), "at": time.strftime("%Y-%m-%d %H:%M")}) + "\n")
    print("batch", b.id, len(names), "requests")


def collect(bid):
    bd = OUT / "batch"
    bid = bid or json.loads((bd / "batches.jsonl").read_text().strip().splitlines()[-1])["id"]
    c = anthropic.Anthropic(api_key=key())
    while (b := c.messages.batches.retrieve(bid)).processing_status != "ended":
        print(time.strftime("%H:%M"), b.request_counts, flush=True)
        time.sleep(60)
    uf = bd / "usage.json"
    usage = json.loads(uf.read_text()) if uf.exists() else {}
    (bd / "raw").mkdir(exist_ok=True)
    bad = []
    for r in c.messages.batches.results(bid):
        n = r.custom_id.split("-", 1)[1]
        if r.result.type != "succeeded":
            print(r.custom_id, r.result.type)
            bad.append(n)
            continue
        m, u = r.result.message, r.result.message.usage
        usage[f"{bid}:{r.custom_id}"] = {"in": u.input_tokens, "out": u.output_tokens,
                                         "cw": u.cache_creation_input_tokens or 0, "cr": u.cache_read_input_tokens or 0}
        txt = "".join(x.text for x in m.content if x.type == "text")
        (bd / "raw" / f"{r.custom_id}.txt").write_text(txt)
        try:
            write(OUT / f"results/{n}.json", parse(txt))
        except Exception as ex:
            print(r.custom_id, "could not parse:", ex)
            bad.append(n)
    uf.write_text(json.dumps(usage, indent=1))
    print("collected", bid, "| failed or unparsed:", bad or "none")


def cost():
    usage = json.loads((OUT / "batch/usage.json").read_text())
    tot = {k: sum(v[k] for v in usage.values()) for k in PRICE}
    print(tot, f"${sum(tot[k] / 1e6 * PRICE[k] for k in PRICE) / 2:.2f} at batch rates, {len(usage)} requests")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["submit", "collect", "cost"])
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    {"submit": lambda: submit(a.only), "collect": lambda: collect(a.arg), "cost": cost}[a.cmd]()
