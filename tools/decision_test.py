"""Blind decision test: does the wiki improve real project decisions? See docs/design.md §5.

    python tools/decision_test.py run   <lens-id>   # answer every scenario twice, then write blind.md
    python tools/decision_test.py score <lens-id> A B B A ...   # the user's picks, one per scenario

Scenarios: exams/_decisions/<lens-id>/scenarios.yaml (context + list). Each scenario is answered by a headless Sonnet
job twice: "base" with no tools, "wiki" with wiki_search.py and the wiki files. Both get the same context, brief and
length limit, and may not name books, authors, notes or sources, so the user can't tell them apart. blind.md shows
them as A/B in random order; key.yaml (don't open it before picking) maps the letters back.
"""
import json
import os
import random
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SEARCH = "Bash(python tools/wiki_search.py:*)"

BRIEF = """You are a senior expert in this project's field, advising the person who runs it.

{context}

Decision: {scenario}

{brief} Do not name any book, author, note, wiki or source. Reply with the answer only."""

DEFAULT_BRIEF = ("Give a concrete recommendation and the reasoning behind it: what to do, why it works, "
                 "when it would backfire, and what to test. At most 200 words, plain prose or a short list.")

WIKI = """Before answering, consult the wiki in this folder: run
`python tools/wiki_search.py "<query>"` two to four times with different wording, then Read the most
relevant node files it lists (wiki/<folder>/<id>.md) and follow their links when useful. Base your reasoning on
what those notes say where they apply, including their conditions and failure cases. After the answer, add a line
"---SOURCES---" and, for each number or claim you took from the notes, the node id it came from (this part is
hidden from the reader)."""
MARK = "---SOURCES---"


def ask(prompt, wiki):
    tools = ["--tools", "Read,Grep,Glob,Bash", "--allowedTools", f"Read,Grep,Glob,{SEARCH}"] if wiki else [
        "--tools", ""]
    cmd = ["claude", "-p", prompt, "--model", "sonnet", "--strict-mcp-config", *tools, "--setting-sources",
           "project", "--no-session-persistence", "--output-format", "json"]
    env = {**os.environ, "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")}
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", env=env)
    d = json.loads(p.stdout)
    if d.get("is_error"):
        raise RuntimeError(d.get("result"))
    text, _, sources = d["result"].strip().partition(MARK)
    text = re.sub(r"\s*\[[\w\-, ]+\]", "", text.strip())  # drop any stray [node-id] citations
    u = d.get("usage", {})
    tok = sum(u.get(k, 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                                     "output_tokens"))
    return text, sources.strip(), tok


def run(lens):
    folder = ROOT / "exams" / "_decisions" / lens
    spec = yaml.safe_load((folder / "scenarios.yaml").read_text(encoding="utf-8"))
    out = folder / "answers"
    out.mkdir(exist_ok=True)
    jobs = []
    for i, sc in enumerate(spec["scenarios"], 1):
        base = BRIEF.format(context=spec["context"], scenario=sc, brief=spec.get("brief", DEFAULT_BRIEF))
        for arm, prompt in (("base", base), ("wiki", base + "\n\n" + WIKI)):
            if not (out / f"{i:02}-{arm}.md").exists():
                jobs.append((i, arm, prompt))

    def go(job):
        i, arm, prompt = job
        text, sources, tok = ask(prompt, arm == "wiki")
        (out / f"{i:02}-{arm}.md").write_text(text + "\n", encoding="utf-8")
        if sources:
            (out / f"{i:02}-{arm}.sources.md").write_text(sources + "\n", encoding="utf-8")
        print(f"{i:02} {arm:4} {tok / 1000:6.1f}k tokens  {len(text.split())} words", flush=True)

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(go, jobs))

    rng = random.Random()
    key, lines = {}, [f"# Blind decision test: {lens}\n", "For each decision, pick the better answer (A or B) for "
                      "your project. Don't open key.yaml until you've picked.\n"]
    for i, sc in enumerate(spec["scenarios"], 1):
        arms = ["base", "wiki"]
        rng.shuffle(arms)
        key[i] = {"A": arms[0], "B": arms[1]}
        lines.append(f"## {i}. {' '.join(sc.split())}\n")
        for letter, arm in zip("AB", arms):
            lines.append(f"### {letter}\n\n{(out / f'{i:02}-{arm}.md').read_text(encoding='utf-8').strip()}\n")
    (folder / "blind.md").write_text("\n".join(lines), encoding="utf-8")
    (folder / "key.yaml").write_text(yaml.safe_dump(key), encoding="utf-8")
    print(f"wrote {folder / 'blind.md'}")


def score(lens, picks):
    folder = ROOT / "exams" / "_decisions" / lens
    key = yaml.safe_load((folder / "key.yaml").read_text(encoding="utf-8"))
    wins = [key[i][p.upper()] for i, p in enumerate(picks, 1)]
    for i, w in enumerate(wins, 1):
        print(f"{i:02} {w}")
    print(f"wiki preferred {wins.count('wiki')}/{len(wins)}")


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2])
    else:
        score(sys.argv[2], sys.argv[3:])
