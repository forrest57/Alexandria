"""Merge reader output (staging/<source-id>/*.md) into wiki/. See docs/design.md §3.2.

    python tools/merge_staging.py <source-id>           # report proposals and problems, write decisions template
    python tools/merge_staging.py <source-id> --apply   # apply staging/<source-id>/decisions.yaml
    ... --round r1                                       # exam re-read round: staging/<source-id>/r1/, only the
                                                         # chunks present; ids of existing nodes are extended

The merger (main thread) edits decisions.yaml between the two runs. One entry per proposed concept:
    <proposed-id>: accept              # becomes a new concept
    <proposed-id>: merge <target-id>   # its notes go into <target-id>; its id and aliases become aliases
    <proposed-id>: refine <target-id>  # accepted, plus a `refines` edge to <target-id>
"""
import re, sys
from collections import defaultdict
from datetime import date
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent))
from check_wiki import EDGE, EVIDENCE, LINK, TYPES  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
WIKI = ROOT / "wiki"
DROP_KEYS = {"summary", "nearest", "seed"}


def parse_block(text):
    m = re.match(r"^\s*---\n(.*?)\n---\n(.*)$", text.strip() + "\n", re.S)
    if not m:
        return None
    meta = yaml.safe_load(m.group(1)) or {}
    body = m.group(2)
    edges_m = re.search(r"^## Edges\n(.*)\Z", body, re.S | re.M)
    edges = [l.strip() for l in edges_m.group(1).splitlines() if l.strip().startswith("- ")] if edges_m else []
    prose = (body[:edges_m.start()] if edges_m else body).strip()
    return {"meta": meta, "prose": prose, "edges": edges}


def load_staging(sid, rnd=None):
    chunks = yaml.safe_load((ROOT / "raw" / sid / "chunks.yaml").read_text(encoding="utf-8"))
    order = [p["id"] for p in chunks["parts"] if p["kind"] == "body"]
    blocks, problems = [], []
    for cid in order:
        f = stage_dir(sid, rnd) / f"{cid}.md"
        if not f.exists():
            if not rnd:
                problems.append(f"missing staging file for chunk {cid}")
            continue
        for i, raw in enumerate(re.split(r"^=====\s*$", f.read_text(encoding="utf-8"), flags=re.M)):
            if not raw.strip():
                continue
            try:
                b = parse_block(raw)
            except yaml.YAMLError as e:
                problems.append(f"{cid} block {i}: bad YAML: {str(e).splitlines()[0]}")
                continue
            if not b or not b["meta"].get("id") or b["meta"].get("type") not in TYPES:
                problems.append(f"{cid} block {i}: not a valid node block")
                continue
            b["chunk"] = cid
            blocks.append(b)
    return blocks, problems


def stage_dir(sid, rnd=None):
    return ROOT / "staging" / sid / (rnd or "")


def load_registry():
    return yaml.safe_load((WIKI / "registry.yaml").read_text(encoding="utf-8")) or {}


def report(sid, rnd=None):
    blocks, problems = load_staging(sid, rnd)
    registry = load_registry()
    alias_to = {a.lower(): cid for cid, e in registry.items() for a in [cid] + (e.get("aliases") or [])}
    proposals = defaultdict(list)
    for b in blocks:
        if b["meta"]["type"] == "concept" and b["meta"]["id"] not in registry:
            proposals[b["meta"]["id"]].append(b)
    counts = defaultdict(int)
    for b in blocks:
        counts[b["meta"]["type"]] += 1
    print(f"{len(blocks)} blocks {dict(counts)}; {len(proposals)} proposed concepts")
    for p in problems:
        print("PROBLEM", p)
    dec_file = stage_dir(sid, rnd) / "decisions.yaml"
    lines = ["# accept | merge <target-id> | refine <target-id>"]
    for pid, bs in sorted(proposals.items()):
        m = bs[0]["meta"]
        hint = [alias_to[a.lower()] for a in [pid, m.get("title", "")] + (m.get("aliases") or []) if
                a.lower() in alias_to]
        nearest = "; ".join(f"{n.get('id')}: {n.get('differs')}" for n in (m.get("nearest") or []) if
                            isinstance(n, dict))
        print(f"- {pid} ({', '.join(b['chunk'] for b in bs)}): {m.get('summary', '')}\n"
              f"    aliases={m.get('aliases')} alias-hit={hint or '-'}\n    nearest: {nearest or '-'}")
        lines.append(f"{pid}: {'merge ' + hint[0] if hint else 'accept'}")
    if proposals and not dec_file.exists():
        dec_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"wrote {dec_file.relative_to(ROOT)}")


def first_page(text, sid):
    m = re.search(r"\(pp?\.\s?([\divxlc]+)", text)
    return f"{sid} p.{m.group(1)}" if m else None


def apply(sid, rnd=None):
    blocks, problems = load_staging(sid, rnd)
    if problems:
        sys.exit("fix staging problems first:\n" + "\n".join(problems))
    registry = load_registry()
    dec_file = stage_dir(sid, rnd) / "decisions.yaml"
    decisions = (yaml.safe_load(dec_file.read_text(encoding="utf-8")) if dec_file.exists() else None) or {}
    idmap, refines = {}, {}
    for pid, d in decisions.items():
        action, _, target = str(d).partition(" ")
        if action == "merge":
            idmap[pid] = target
        elif action == "refine":
            refines[pid] = target
        elif action != "accept":
            sys.exit(f"bad decision for {pid}: {d}")

    # existing wiki nodes are merged into, not overwritten
    nodes = {}
    for type_, folder in TYPES.items():
        for f in (WIKI / folder).glob("*.md"):
            b = parse_block(f.read_text(encoding="utf-8"))
            nodes[f.stem] = {"meta": b["meta"], "prose": [b["prose"]] if b["prose"] else [], "edges": b["edges"]}
    existing = set(nodes)
    new_summary = {}
    for b in blocks:
        m = b["meta"]
        nid = idmap.get(m["id"], m["id"])
        if m["type"] != "concept" and not (rnd and nid in existing):
            base, k = nid, 2
            while nid in nodes:
                nid = f"{base}-{k}"
                k += 1
            if nid != m["id"]:
                idmap.setdefault(f"{b['chunk']}:{m['id']}", nid)
        if nid in nodes:
            n = nodes[nid]
            n["meta"]["aliases"] = sorted(set(n["meta"].get("aliases") or []) | set(m.get("aliases") or []))
            n["meta"]["sources"] = sorted(set(n["meta"].get("sources") or []) | set(m.get("sources") or []))
            if nid != m["id"]:  # merged proposal: keep its id and title as aliases
                n["meta"]["aliases"] = sorted(set(n["meta"]["aliases"]) | {m["id"].replace("-", " ")})
            elif n.pop("title_pending", False):
                n["meta"]["title"] = m["title"]
        else:
            n = nodes[nid] = {"meta": {k: v for k, v in m.items() if k not in DROP_KEYS}, "prose": [], "edges": [],
                              "chunk": b["chunk"]}
            n["meta"]["id"] = nid
            if m["type"] == "concept":
                n["meta"]["status"] = "draft"
                if nid in registry:  # a seed: keep the index aliases
                    n["meta"]["aliases"] = sorted(set(registry[nid].get("aliases") or []) |
                                                  set(m.get("aliases") or []))
                if nid != m["id"]:  # first block of a merged proposal: title waits for the target's own block
                    n["meta"]["aliases"] = sorted(set(n["meta"].get("aliases") or []) |
                                                  {m["id"].replace("-", " ")})
                    n["meta"]["title"] = nid.replace("-", " ").capitalize()
                    n["title_pending"] = True
        if b["prose"] and b["prose"] not in n["prose"]:
            n["prose"].append(b["prose"])
        n.setdefault("chunks", set()).add(b["chunk"])
        n["edges"] += [(b["chunk"], e) for e in b["edges"]]
        if m["type"] == "concept" and m.get("summary") and nid not in new_summary:
            new_summary[nid] = m["summary"]
        if m["id"] in refines:
            ev = first_page(b["prose"], sid)
            if ev:
                n["edges"].append((b["chunk"], f"- refines [[{refines[m['id']]}]] — {ev}"))

    # seeds linked to but never written about get a stub from the registry summary
    alias_to = {a.lower(): cid for cid, e in registry.items() for a in [cid] + (e.get("aliases") or [])}
    linked = set()
    for n in nodes.values():
        for _, e in [x if isinstance(x, tuple) else (None, x) for x in n["edges"]]:
            m = EDGE.match(e)
            if m:
                linked.add(m.group(2))
        for p in n["prose"]:
            linked.update(LINK.findall(p))

    def resolve(target, chunk):
        t = idmap.get(f"{chunk}:{target}", idmap.get(target, target))
        if t in nodes:
            return t
        if t.lower() in alias_to and alias_to[t.lower()] in nodes:
            return alias_to[t.lower()]
        if t in registry:  # an unwritten seed: make a stub
            nodes[t] = {"meta": {"id": t, "type": "concept", "title": t.replace("-", " ").capitalize(),
                                 "aliases": registry[t].get("aliases") or [], "sources": [], "status": "stub"},
                        "prose": [registry[t]["summary"] + " (Stub from the registry; no source notes yet.)"],
                        "edges": [], "chunks": set()}
            return t
        return None

    dropped = defaultdict(int)
    for nid in list(nodes):
        n = nodes[nid]
        out = []
        for item in n["edges"]:
            chunk, e = item if isinstance(item, tuple) else (None, item)
            m = EDGE.match(e)
            if not m:
                dropped["unparseable"] += 1
                continue
            rel, target, ev = m.groups()
            t = resolve(target, chunk)
            if not t:
                dropped["unknown target"] += 1
                continue
            if not ev or not EVIDENCE.match(ev.strip()):
                dropped["no valid evidence"] += 1
                continue
            if t == nid:
                continue
            line = f"- {rel} [[{t}]] — {ev.strip()}"
            if line not in out:
                out.append(line)
        n["edges"] = out
        chunk = next(iter(n.get("chunks") or [None]))
        fixed = []
        for p in n["prose"]:
            def relink(mm):
                t = resolve(mm.group(1), chunk)
                if t:
                    return f"[[{t}]]"
                dropped["unknown inline link"] += 1
                return mm.group(1).replace("-", " ")
            fixed.append(LINK.sub(relink, p))
        n["prose"] = fixed

    # write nodes and registry
    for nid, n in nodes.items():
        meta = n["meta"]
        if meta["type"] == "concept":  # aliases: case-insensitively unique, never the id itself
            seen = {nid.lower(), nid.replace("-", " ").lower()}
            meta["aliases"] = [a for a in meta.get("aliases") or []
                               if a.lower() not in seen and not seen.add(a.lower())]
        folder = WIKI / TYPES[meta["type"]]
        folder.mkdir(exist_ok=True)
        text = "---\n" + yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=120) + "---\n"
        text += "\n\n".join(n["prose"]) + "\n"
        if n["edges"]:
            text += "\n## Edges\n" + "\n".join(n["edges"]) + "\n"
        (folder / f"{nid}.md").write_text(text, encoding="utf-8")
        if meta["type"] == "concept":
            entry = registry.setdefault(nid, {})
            entry["aliases"] = meta.get("aliases") or []
            entry["summary"] = entry.get("summary") or new_summary.get(nid, meta["title"])
            entry.pop("seed", None)
    unused = [cid for cid, e in registry.items() if e.get("seed")]
    for cid in unused:
        del registry[cid]
    # aliases: canonical lists must match the nodes and stay unique
    header = (WIKI / "registry.yaml").read_text(encoding="utf-8").split("\n\n")[0]
    (WIKI / "registry.yaml").write_text(header + "\n\n" + yaml.safe_dump(registry, sort_keys=True, allow_unicode=True,
                                                                         width=120), encoding="utf-8")

    counts = defaultdict(int)
    for b in blocks:
        counts[b["meta"]["type"]] += 1
    with (WIKI / "log.md").open("a", encoding="utf-8") as log:
        log.write(f"\n{date.today()} {'re-read ' + rnd if rnd else 'study'} {sid} — merged {len(blocks)} reader blocks {dict(counts)} from "
                  f"{len({b['chunk'] for b in blocks})} chunks; {sum(1 for d in decisions.values() if str(d) == 'accept')}"
                  f" concepts accepted, {len(idmap and [1 for d in decisions.values() if str(d).startswith('merge')])} "
                  f"merged, {len(refines)} refined; {len(unused)} unused seeds removed; dropped {dict(dropped)}.\n")
    print(f"wrote {len(nodes)} nodes; unused seeds removed: {unused}; dropped: {dict(dropped)}")


if __name__ == "__main__":
    sid = sys.argv[1]
    rnd = sys.argv[sys.argv.index("--round") + 1] if "--round" in sys.argv else None
    apply(sid, rnd) if "--apply" in sys.argv else report(sid, rnd)
