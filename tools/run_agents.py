"""Run a pipeline stage as headless Sonnet jobs. See docs/design.md §4.1.

    python tools/run_agents.py read    <source-id> [--chunks a,b]                (packed)
    python tools/run_agents.py reread  <source-id> --round r1 [--chunks a,b]  (packed)
    python tools/run_agents.py examine <source-id> [--chunks a,b]
    python tools/run_agents.py answer  <source-id> --round r0 [--batch 5]
    python tools/run_agents.py grade   <source-id> --round r0 [--batch 5]
    python tools/run_agents.py audit   <source-id> [--round r0] [--chunks a,b]   (packed, no tools)
    options: --parallel 6  --force (rerun jobs whose output already exists)  --dry (print prompts only)

read, reread and audit are packed: tools/pack_read.py or pack_audit.py puts the brief, registry, pages and nodes into
one prompt on stdin, and `claude -p` answers in one turn with no tools, no prompt cache and a one-line system prompt
(the reply is saved as the output file). An agentic job re-reads its whole context on every tool call, which cost
readers ~60 turns and ~270k tokens per chapter. examine, answer and grade stay agentic (file tools, plus
wiki_search.py for answerers: finding notes is what they test). Jobs whose output files already exist are skipped, so
a stage cut off by a usage limit is resumed by running the same command again. Logs: staging/_runs/<stage>-<time>/.
"""
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exam_score import latest  # noqa: E402
from check_wiki import load_nodes  # noqa: E402
from pack_audit import clean_yaml, pack
from pack_read import clean_md, pack as pack_read  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BRIEFS = {
    "read": ".claude/skills/study/reader-brief.md",
    "reread": ".claude/skills/study/reader-brief.md",
    "examine": ".claude/skills/exam/examiner-brief.md",
    "answer": ".claude/skills/exam/answerer-brief.md",
    "grade": ".claude/skills/exam/examiner-brief.md",
    "audit": ".claude/skills/exam/auditor-brief.md",
}
TOOLS = "Read,Write,Edit,Grep,Glob"
SEARCH = "Bash(python tools/wiki_search.py:*)"


def arg(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def body_chunks(sid):
    parts = yaml.safe_load((ROOT / "raw" / sid / "chunks.yaml").read_text(encoding="utf-8"))["parts"]
    title = yaml.safe_load((ROOT / "wiki/sources" / f"{sid}.md").read_text(encoding="utf-8").split("---")[1])["title"]
    only = arg("--chunks")
    chunks = [p for p in parts if p["kind"] == "body" and (not only or p["id"] in only.split(","))]
    return chunks, title


def raw_tokens(sid, chunk):
    """Rough token count of the pages a reader of this chunk opens (4 characters per token)."""
    ranges = [chunk["pdf"]] + [n["pdf"] for n in chunk.get("notes") or []]
    pages = ROOT / "raw" / sid / "pages"
    return sum(len((pages / f"{i:04}.txt").read_text(encoding="utf-8")) for a, b in ranges
               for i in range(a, b + 1)) // 4


def open_questions(chunk_dir, upto):
    grades, n = latest(chunk_dir, upto)
    return grades, [q for q in range(1, n + 1) if grades.get(q, {}).get("grade") != "correct"]


def jobs_for(stage, sid, rnd):
    chunks, title = body_chunks(sid)
    exam = ROOT / "exams" / sid
    head = f"Working dir {ROOT.as_posix()}. Read {BRIEFS[stage]} and follow it exactly"
    jobs = []
    if stage == "read":
        # packed: one chunk per job, pages and registry in the prompt via stdin, no tools (tools/pack_read.py)
        for c in chunks:
            out = f"staging/{sid}/{c['id']}.md"
            if "--force" in sys.argv or not (ROOT / out).exists():
                jobs.append((c["id"], "Follow the reader brief at the top of the input. Reply with the staging file only.",
                             [out], pack_read(sid, c, title)))
        return jobs
    if stage == "audit":
        # packed: one chapter per job, everything in the prompt via stdin, no tools (docs/design.md §3.3)
        nodes = load_nodes()[0]
        for c in chunks:
            if rnd != "r0" and not (exam / c["id"] / f"gaps-r{int(rnd[1:]) - 1}.yaml").exists():
                continue  # later rounds re-audit only chapters that were reread
            out = f"exams/{sid}/{c['id']}/audit-{rnd}.yaml"
            jobs.append((f"audit-{c['id']}", "Follow the auditor brief at the top of the input. Reply with YAML only.",
                         [out], pack(sid, c, nodes)))
        return jobs
    if stage in ("reread", "examine"):
        for c in chunks:
            if stage == "examine":
                if "lines" in c:
                    raise SystemExit("chapter exams of web-page chunks are not supported; use the audit")
                a, b = c["pdf"]
                fill = (f"source_id={sid}, title=\"{title}\", chunk_id={c['id']}, pdf_from={a}, pdf_to={b}, "
                        f"notes_ranges={c.get('notes') or 'none'}")
                n = 10 if b - a + 1 >= 10 else (8 if b - a + 1 >= 7 else 5)
                jobs.append((c["id"], f"{head}, Part 1 only. Fill-ins: {fill}, n={n}.",
                             [f"exams/{sid}/{c['id']}/questions.md", f"exams/{sid}/{c['id']}/key.md"]))
            else:
                d = exam / c["id"]
                prev = d / f"gaps-r{int(rnd[1:]) - 1}.yaml"
                if prev.exists():  # packed audit (docs/design.md §3.3)
                    gaps = yaml.safe_load(prev.read_text(encoding="utf-8")) or []
                elif d.exists():  # chapter exam: gap lines from the grades files
                    grades, todo = open_questions(d, None)
                    gaps = [{"pages": grades[q]["pages"], "status": grades[q]["grade"], "concept": "-",
                             "gap": grades[q].get("gap", ""), "see": []} for q in todo if q in grades]
                else:
                    continue
                if not gaps:
                    continue
                jobs.append((c["id"], "Follow the reader brief at the top of the input, in Re-read mode. Reply with "
                             "the staging file only.", [f"staging/{sid}/{rnd}/{c['id']}.md"],
                             pack_read(sid, c, title, gaps, rnd)))
        return jobs
    # answer / grade: batches of chunks in one job
    prev = f"r{int(rnd[1:]) - 1}" if rnd != "r0" else None
    todo = []
    for c in chunks:
        d = exam / c["id"]
        if stage == "answer":
            qs = (list(range(1, latest(d)[1] + 1)) if rnd == "r0" else open_questions(d, prev)[1])
            if qs:
                todo.append((c["id"], qs, d / f"answers-{rnd}.md"))
        elif (d / f"answers-{rnd}.md").exists():
            todo.append((c["id"], None, d / f"grades-{rnd}.yaml"))
    if "--force" not in sys.argv:
        todo = [x for x in todo if not x[2].exists()]
    size = int(arg("--batch", 5))
    for i in range(0, len(todo), size):
        part = todo[i:i + size]
        if stage == "answer":
            lines = "\n".join(f"- {cid}: questions {','.join(map(str, qs))}" for cid, qs, _ in part)
            prompt = (f"{head}, with source_id={sid}, round={rnd}, once per chunk below (answer only the listed "
                      f"questions, keep their numbers, one answers-{rnd}.md per chunk dir):\n{lines}")
        else:
            lines = "\n".join(f"- {cid}" for cid, _, _ in part)
            prompt = (f"{head}, Part 2 only, with source_id={sid}, round={rnd}, once per chunk below. Grade only "
                      f"the questions answered in answers-{rnd}.md, keep their numbers, write grades-{rnd}.yaml "
                      f"(UTF-8). Open every cited wiki node. Gap lines in your own words, never 8+ words from "
                      f"raw/:\n{lines}")
        jobs.append((f"{stage}-{rnd}-{i // size + 1}", prompt, [str(p.relative_to(ROOT)) for _, _, p in part]))
    return jobs


def run(job, log_dir, stage):
    name, prompt, outputs = job[:3]
    stdin = job[3] if len(job) > 3 else None
    tools = "" if stdin else TOOLS + (",Bash" if stage == "answer" else "")
    allowed = TOOLS + (f",{SEARCH}" if stage == "answer" else "")
    cmd = ["claude", "-p", prompt, "--model", "sonnet", "--strict-mcp-config", "--tools", tools,
           "--allowedTools", allowed, "--permission-mode", "acceptEdits", "--setting-sources", "project",
           "--no-session-persistence", "--output-format", "json"]
    if stdin:  # packed: the brief is in the input, so drop Claude Code's own system prompt and skill list (5.5k -> 1.8k)
        cmd += ["--system-prompt", "You follow the brief at the top of the input exactly.", "--disable-slash-commands"]
    t = time.time()
    # jobs call `python tools/wiki_search.py`: make that this interpreter (the venv) on every platform
    env = {**os.environ, "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")}
    if stdin:  # a one-shot packed job gains nothing from the prompt cache, which bills writes at up to 2x input
        env["DISABLE_PROMPT_CACHING"] = "1"
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", input=stdin, env=env)
    (log_dir / f"{name}.json").write_text(p.stdout or p.stderr, encoding="utf-8")
    try:
        d = json.loads(p.stdout)
        if stdin and not d.get("is_error"):
            (ROOT / outputs[0]).parent.mkdir(parents=True, exist_ok=True)
            clean = clean_yaml if stage == "audit" else clean_md
            (ROOT / outputs[0]).write_text(clean(d.get("result") or ""), encoding="utf-8")
        u = d.get("usage", {})
        tok = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get(
            "cache_read_input_tokens", 0) + u.get("output_tokens", 0)
        ok = not d.get("is_error") and all((ROOT / o).exists() for o in outputs)
        msg = (d.get("result") or "").strip().splitlines()[-1:] or [""]
        return name, ok, tok, time.time() - t, msg[0][:160]
    except (json.JSONDecodeError, TypeError):
        return name, False, 0, time.time() - t, (p.stderr or p.stdout).strip()[:160]


def main():
    stage, sid = sys.argv[1], sys.argv[2]
    rnd = arg("--round", "r0")
    jobs = jobs_for(stage, sid, rnd)
    if "--force" not in sys.argv:
        jobs = [j for j in jobs if not all((ROOT / o).exists() for o in j[2])]
    if "--dry" in sys.argv:
        for j in jobs:
            print(f"== {j[0]} -> {j[2]}\n{j[1]}\n")
        return
    if not jobs:
        print("nothing to do (all outputs exist; --force to rerun)")
        return
    log_dir = ROOT / "staging" / "_runs" / f"{stage}-{sid}-{time.strftime('%Y%m%d-%H%M%S')}"
    log_dir.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(int(arg("--parallel", 6))) as pool:
        results = list(pool.map(lambda j: run(j, log_dir, stage), jobs))
    for name, ok, tok, sec, msg in results:
        print(f"{'ok  ' if ok else 'FAIL'} {name:50} {tok / 1000:6.0f}k {sec:5.0f}s  {msg}")
    print(f"{sum(r[1] for r in results)}/{len(results)} ok, {sum(r[2] for r in results) / 1000:.0f}k tokens; "
          f"logs {log_dir.relative_to(ROOT)}")
    if stage in ("read", "reread"):
        subprocess.run([sys.executable, str(ROOT / "tools/check_staging.py"), sid]
                       + (["--round", rnd] if stage == "reread" else []), cwd=ROOT)


if __name__ == "__main__":
    main()
