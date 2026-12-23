"""Check reader output before the merge. See docs/design.md §4.1.

    python tools/check_staging.py <source-id> [--round rN]

Fixes in place: unquoted YAML values containing ": ". Reports, per staging file: bad blocks, missing fields, bad
edges (relation, evidence, unknown target), claims/parameters/examples without an edge to a concept, prose without a
page ref, and 8-word runs copied from raw/. Exit code 1 if anything is reported.
"""
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_wiki import EDGE, EVIDENCE, LINK, COPY_RUN, RELS, TYPES, raw_ngrams, words  # noqa: E402
from merge_staging import load_registry, parse_block, stage_dir  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PAGE_REF = re.compile(r"\((?:(?:pp?\.|pdf) ?[\divxlc]+|§\w|@\d+:\d\d|frames \d+)", re.I)
UNQUOTED = re.compile(r"^(\w+): (?!['\"\[{|>])(.*: .*)$")


def quote_values(text):
    out, in_meta = [], False
    for line in text.splitlines():
        if line.strip() == "---":
            in_meta = not in_meta
        elif in_meta and (m := UNQUOTED.match(line)):
            line = f'{m.group(1)}: "{m.group(2).replace(chr(34), chr(39))}"'
        out.append(line)
    return "\n".join(out) + "\n"


def main():
    sid = sys.argv[1]
    rnd = sys.argv[sys.argv.index("--round") + 1] if "--round" in sys.argv else None
    files = sorted(f for f in stage_dir(sid, rnd).glob("*.md") if f.name != "STATUS.md")  # pipeline.py stop notes
    in_wiki = {p.stem for t in TYPES.values() for p in (ROOT / "wiki" / t).glob("*.md")}
    known = set(load_registry()) | in_wiki
    parsed = {}
    for f in files:
        text = f.read_text(encoding="utf-8")
        fixed = quote_values(text)
        if fixed != text:
            f.write_text(fixed, encoding="utf-8")
        parsed[f] = re.split(r"^=====\s*$", fixed, flags=re.M)
    for f, raws in parsed.items():
        for raw in raws:
            try:
                b = raw.strip() and parse_block(raw)
                if b and b["meta"].get("id"):
                    known.add(b["meta"]["id"])
            except yaml.YAMLError:
                pass
    concepts = {k for k in known if (ROOT / "wiki/concepts" / f"{k}.md").exists()} | set(load_registry())
    grams = raw_ngrams(sid)
    bad = 0
    for f, raws in parsed.items():
        probs = []
        for i, raw in enumerate(raws):
            if not raw.strip():
                continue
            try:
                b = parse_block(raw)
            except yaml.YAMLError as e:
                probs.append(f"block {i}: bad YAML: {str(e).splitlines()[0]}")
                continue
            if not b or b["meta"].get("type") not in TYPES or not b["meta"].get("id"):
                probs.append(f"block {i}: not a valid node block")
                continue
            m, nid = b["meta"], b["meta"]["id"]
            if m["type"] == "concept" and m.get("id") in concepts:
                pass
            elif not m.get("title"):
                probs.append(f"{nid}: no title")
            edge_only = rnd and not b["prose"].strip() and b["edges"]  # reread link fix: reuses an id, adds an edge
            if m["type"] != "concept" and not edge_only and not PAGE_REF.search(b["prose"]):
                probs.append(f"{nid}: prose has no page ref")
            targets = []
            for e in b["edges"]:
                em = EDGE.match(e)
                if not em:
                    probs.append(f"{nid}: malformed edge: {e}")
                    continue
                if em.group(1) not in RELS:
                    probs.append(f"{nid}: unknown relation: {e}")
                if not EVIDENCE.match((em.group(3) or "").strip()):
                    probs.append(f"{nid}: bad evidence: {e}")
                targets.append(em.group(2))
            for t in targets + LINK.findall(b["prose"]):
                if t not in known:
                    probs.append(f"{nid}: unknown target [[{t}]]")
            appends = rnd and nid in in_wiki  # reread adds prose to an existing node, which has its edges
            if m["type"] in ("claim", "parameter", "example") and not appends and not any(t in concepts or t in known
                                                                                         for t in targets):
                probs.append(f"{nid}: no edge")
            w = words(b["prose"])
            runs = {" ".join(w[j:j + COPY_RUN]) for j in range(len(w) - COPY_RUN + 1)} & grams
            for r in sorted(runs)[:3]:
                probs.append(f"{nid}: copied run: {r}")
        bad += len(probs)
        print(f"{'ok  ' if not probs else 'FIX '} {f.relative_to(ROOT)}")
        for p in probs:
            print(f"      {p}")
    print(f"{len(files)} files, {bad} problems")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
