"""Run a stage of Alexandria end to end, resuming from what is on disk. See docs/design.md §4.2.

    python tools/pipeline.py study <source-id>

Each step has a done() check against files on disk; the runner starts at the first step that isn't done, so rerunning
the command resumes (after a usage limit, a fix, or a decision). It stops only where a person must judge, writes the
reason to staging/<source-id>/STATUS.md, prints it and exits 2:
- seeding the registry from the book's index (which terms are concepts),
- staging problems the check can't fix (copied runs, broken edges),
- the merge decisions for proposed concepts,
- wiki lint errors.

Study steps: seed → read (packed reader jobs) → check staging → merge report → (decisions) → merge apply → lint.
"""
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
UNREVIEWED = "# UNREVIEWED"


def sh(*args):
    p = subprocess.run([PY, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    return p.returncode, (p.stdout + p.stderr).strip()


def stop(sid, reason, detail=""):
    text = f"# {sid}: stopped\n\n{reason}\n\nRerun `python tools/pipeline.py study {sid}` when done.\n"
    if detail:
        text += f"\n```\n{detail[-4000:]}\n```\n"
    (ROOT / "staging" / sid).mkdir(parents=True, exist_ok=True)
    (ROOT / "staging" / sid / "STATUS.md").write_text(text, encoding="utf-8")
    print(f"STOP: {reason}\n(staging/{sid}/STATUS.md)")
    sys.exit(2)


def study(sid):
    stage = ROOT / "staging" / sid
    body = [p["id"] for p in yaml.safe_load((ROOT / "raw" / sid / "chunks.yaml").read_text(encoding="utf-8"))["parts"]
            if p["kind"] == "body"]
    merged = f" study {sid} " in (ROOT / "wiki/log.md").read_text(encoding="utf-8")
    decisions = stage / "decisions.yaml"

    def step(name):
        print(f"== {name}", flush=True)

    # 1. seed: needs judgment (which index terms are concepts), so the pipeline only checks it happened
    seeds = ROOT / "raw" / sid / "index_seeds.yaml"
    has_seeds = seeds.exists() and yaml.safe_load(seeds.read_text(encoding="utf-8"))
    if not merged and has_seeds and not (stage / "seeded").exists():
        stop(sid, f"Seed the registry from {seeds.relative_to(ROOT).as_posix()} (study skill step 1), then create "
                  f"staging/{sid}/seeded (empty file).")

    # 2. read: packed reader jobs; run_agents skips chunks whose staging file exists
    missing = [c for c in body if not (stage / f"{c}.md").exists()]
    if not merged and missing:
        step(f"read {len(missing)} chunks")
        subprocess.run([PY, "tools/run_agents.py", "read", sid], cwd=ROOT)
        missing = [c for c in body if not (stage / f"{c}.md").exists()]
        if missing:
            stop(sid, f"{len(missing)} chunks have no staging file (job failures or a usage limit): "
                      f"{', '.join(missing)}. Check staging/_runs/, then rerun.")

    if not merged:
        # 3. check staging (also fixes YAML quoting in place)
        step("check staging")
        code, out = sh("tools/check_staging.py", sid)
        if code:
            stop(sid, "Fix the staging problems below (reword copied runs by hand), then rerun.", out)

        # 4. merge report; proposals need decisions
        if not decisions.exists() or decisions.read_text(encoding="utf-8").startswith(UNREVIEWED):
            step("merge report")
            code, out = sh("tools/merge_staging.py", sid)
            if decisions.exists():
                text = decisions.read_text(encoding="utf-8")
                if not text.startswith(UNREVIEWED):
                    decisions.write_text(f"{UNREVIEWED}: delete this line once every entry is decided\n{text}",
                                         encoding="utf-8")
                stop(sid, f"Decide each proposed concept in staging/{sid}/decisions.yaml (accept | merge <id> | "
                          f"refine <id>; `tools/wiki_search.py --similar` gives duplicate hints), then delete its "
                          f"first line.", out)

        # 5. merge apply
        step("merge apply")
        code, out = sh("tools/merge_staging.py", sid, "--apply")
        print(out)
        if code:
            stop(sid, "Merge failed.", out)

    # 6. lint (no tokens; always run)
    step("lint")
    code, out = sh("tools/check_wiki.py", "--quiet")
    if code:
        stop(sid, "Fix the wiki lint errors below (reword copied runs by hand), then rerun.", out)
    (stage / "STATUS.md").unlink(missing_ok=True)
    print(f"done: {sid} is studied and the wiki lints clean. Next: review the diff and commit.")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "study":
        sys.exit(__doc__)
    study(sys.argv[2])
