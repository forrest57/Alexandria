"""Score exams. See docs/design.md §3.3.

    python tools/exam_score.py <source-id>                # per-chunk table over all rounds
    python tools/exam_score.py <source-id> --open <round> # per chunk: question numbers still not correct

Each question counts with its latest grade (correct = 1, partial = 0.5, missing/wrong = 0). A chunk passes at >= 80%.
"""
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
POINTS = {"correct": 1.0, "covered": 1.0, "partial": 0.5, "missing": 0.0, "wrong": 0.0}
PASS = 0.8


def latest(chunk_dir, upto=None):
    grades = {}
    for f in sorted(chunk_dir.glob("grades-r*.yaml")):
        if upto and f.stem.split("-")[1] > upto:
            continue
        for g in yaml.safe_load(f.read_text(encoding="utf-8")) or []:
            grades[g["q"]] = g
    n = sum(1 for l in (chunk_dir / "questions.md").read_text(encoding="utf-8").splitlines() if l[:1].isdigit())
    return grades, n


def main():
    sid = sys.argv[1]
    exam_dir = ROOT / "exams" / sid
    if "--open" in sys.argv:
        upto = sys.argv[sys.argv.index("--open") + 1]
        for d in sorted(p for p in exam_dir.iterdir() if p.is_dir()):
            grades, n = latest(d, upto)
            score = sum(POINTS[g["grade"]] for g in grades.values()) / n
            todo = [q for q in range(1, n + 1) if grades.get(q, {}).get("grade") != "correct"]
            if score < PASS and todo:
                print(f"{d.name}: {','.join(map(str, todo))}")
        return
    total = []
    print(f"{'chunk':45} {'n':>3} {'score':>6}  rounds")
    for d in sorted(p for p in exam_dir.iterdir() if p.is_dir()):
        rounds = []
        for f in sorted(d.glob("grades-r*.yaml")):
            grades, n = latest(d, f.stem.split("-")[1])
            rounds.append(sum(POINTS[g["grade"]] for g in grades.values()) / n)
        if not rounds:
            continue
        total.append(rounds[-1])
        print(f"{d.name:45} {n:>3} {rounds[-1]:>6.0%}  {' -> '.join(f'{r:.0%}' for r in rounds)}"
              f"{'' if rounds[-1] >= PASS else '  BELOW'}")
    if total:
        print(f"mean {sum(total) / len(total):.0%}; {sum(t >= PASS for t in total)}/{len(total)} chunks pass")
    audit_table(exam_dir)


def audit_table(exam_dir):
    """Packed audits (docs/design.md §3.3): a point counts 1 if covered, 0.5 if partial. Later rounds re-audit
    the whole chapter, so each round's score stands on its own."""
    total = []
    for d in sorted(p for p in exam_dir.iterdir() if p.is_dir()):
        rounds = []
        for f in sorted(d.glob("audit-r*.yaml")):
            pts = (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("points") or []
            if pts:
                rounds.append((len(pts), sum(POINTS.get(p["status"], 0.0) for p in pts) / len(pts)))
        if not rounds:
            continue
        if not total:
            print(f"\n{'audit chunk':45} {'pts':>3} {'score':>6}  rounds")
        n, s = rounds[-1]
        total.append(s)
        print(f"{d.name:45} {n:>3} {s:>6.0%}  {' -> '.join(f'{r:.0%}' for _, r in rounds)}"
              f"{'' if s >= PASS else '  BELOW'}")
    if total:
        print(f"audit mean {sum(total) / len(total):.0%}; {sum(t >= PASS for t in total)}/{len(total)} chunks pass")


if __name__ == "__main__":
    main()
