"""Lint the wiki. See docs/design.md §4.4. Exit code 1 if there are errors.

    python tools/check_wiki.py            # errors and warnings
    python tools/check_wiki.py --quiet    # errors only
"""
import re, sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WIKI = ROOT / "wiki"
TYPES = {"concept": "concepts", "claim": "claims", "parameter": "parameters", "example": "examples",
         "source": "sources"}
REQUIRED = {
    "concept": ["aliases"],
    "claim": ["stance_of"],
    "parameter": ["value", "unit", "context"],
    "example": ["media", "ref"],
    "source": ["kind", "author", "year", "license", "raw_path", "original_filename"],
}
RELS = {"supports", "contradicts", "refines", "example-of", "depends-on", "measured-in"}
EDGE = re.compile(r"^- (\S+) \[\[([^\]|]+)(?:\|[^\]]*)?\]\]\s*(?:—\s*(.*))?$")
EVIDENCE = re.compile(r"^([a-z0-9-]+) (p\.[\divxlc]+(?:[–-][\divxlc]+)?|pdf \d+(?:[–-]\d+)?|@\d+:\d\d(?::\d\d)?|"
                      r"§.+|frames \d+[–-]\d+)$", re.I)
LINK = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]")
COPY_RUN = 8


def words(text):
    return re.findall(r"[a-z0-9']+", text.lower().replace("’", "'"))


def load_nodes():
    nodes, errors = {}, []
    for type_, folder in TYPES.items():
        for f in sorted((WIKI / folder).glob("*.md")):
            text = f.read_text(encoding="utf-8")
            m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
            if not m:
                errors.append(f"{f.relative_to(ROOT)}: no frontmatter")
                continue
            try:
                meta = yaml.safe_load(m.group(1)) or {}
            except yaml.YAMLError as e:
                errors.append(f"{f.relative_to(ROOT)}: bad frontmatter: {e}")
                continue
            nodes[f.stem] = {"meta": meta, "body": m.group(2), "path": f, "folder_type": type_}
    return nodes, errors


def raw_ngrams(source_id, cache={}):
    if source_id not in cache:
        grams = set()
        d = ROOT / "raw" / source_id
        for page in sorted((d / "pages").glob("*.txt")) + ([d / "page.md"] if (d / "page.md").exists() else []):
            text = page.read_text(encoding="utf-8")
            text = text if page.name == "page.md" else text.split("\n", 1)[-1]  # pages start with a [pdf N | p. X] line
            w = words(re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text))  # rejoin words hyphenated at line ends
            grams.update(" ".join(w[i:i + COPY_RUN]) for i in range(len(w) - COPY_RUN + 1))
        cache[source_id] = grams
    return cache[source_id]


def main():
    quiet = "--quiet" in sys.argv
    nodes, errors = load_nodes()
    warnings = []
    registry = yaml.safe_load((WIKI / "registry.yaml").read_text(encoding="utf-8")) or {}
    incoming = defaultdict(list)

    for nid, n in nodes.items():
        meta, where = n["meta"], n["path"].relative_to(ROOT)
        if meta.get("id") != nid:
            errors.append(f"{where}: id {meta.get('id')!r} does not match file name")
        if meta.get("type") != n["folder_type"]:
            errors.append(f"{where}: type {meta.get('type')!r} but folder is {TYPES[n['folder_type']]}/")
        for key in ["title"] + REQUIRED.get(meta.get("type"), []):
            if key not in meta:
                errors.append(f"{where}: missing {key}")
        if meta.get("type") in ("claim", "parameter", "example") and \
                not re.search(r"\((?:pp?\.\s?[\divxlc]+|pdf \d+|@\d+:\d\d|§|frames \d+)", n["body"]):
            errors.append(f"{where}: body has no page reference like (p. 42)")
        if meta.get("type") == "parameter" and "range" not in meta:
            warnings.append(f"{where}: parameter without range")
        for s in meta.get("sources") or []:
            if s not in nodes or nodes[s]["meta"].get("type") != "source":
                errors.append(f"{where}: unknown source {s!r}")

        body = n["body"]
        edges_section = re.search(r"^## Edges\n(.*?)(?=^## |\Z)", body, re.S | re.M)
        for line in (edges_section.group(1).splitlines() if edges_section else []):
            if not line.strip():
                continue
            m = EDGE.match(line.strip())
            if not m:
                errors.append(f"{where}: unparseable edge: {line.strip()}")
                continue
            rel, target, evidence = m.groups()
            if rel not in RELS:
                errors.append(f"{where}: unknown rel {rel!r}")
            if target not in nodes:
                errors.append(f"{where}: edge to missing node [[{target}]]")
            ev = EVIDENCE.match((evidence or "").strip())
            if not ev:
                errors.append(f"{where}: edge without valid evidence: {line.strip()}")
            elif ev.group(1) not in nodes:
                errors.append(f"{where}: evidence cites unknown source {ev.group(1)!r}")
            incoming[target].append((rel, nid))
        for target in LINK.findall(body):
            if target not in nodes:
                errors.append(f"{where}: link to missing node [[{target}]]")
            else:
                incoming[target].append(("link", nid))

        # copy check: no run of COPY_RUN words shared with the raw text of the node's sources
        if meta.get("type") != "source":
            prose = LINK.sub(lambda m: m.group(1).replace("-", " "), edges_section and body.replace(
                edges_section.group(0), "") or body)
            w = words(prose)
            for s in meta.get("sources") or []:
                if nodes.get(s, {}).get("meta", {}).get("kind") == "image-set":
                    continue  # images only: no text to copy from
                grams = raw_ngrams(s)
                if not grams:
                    warnings.append(f"{where}: raw/{s}/pages missing, copy check skipped")
                    continue
                hits = [" ".join(w[i:i + COPY_RUN]) for i in range(len(w) - COPY_RUN + 1)
                        if " ".join(w[i:i + COPY_RUN]) in grams]
                if hits:
                    errors.append(f"{where}: {len(hits)} {COPY_RUN}-word run(s) copied from {s}: \"{hits[0]}\"")

    # registry
    alias_owner = Counter()
    for cid, entry in registry.items():
        if cid not in nodes or nodes[cid]["meta"].get("type") != "concept":
            errors.append(f"registry.yaml: {cid!r} has no concept node")
        for a in [cid] + list((entry or {}).get("aliases") or []):
            alias_owner[a.lower()] += 1
        if not (entry or {}).get("summary"):
            errors.append(f"registry.yaml: {cid!r} has no summary")
    for a, count in alias_owner.items():
        if count > 1:
            errors.append(f"registry.yaml: alias {a!r} used {count} times")
    for nid, n in nodes.items():
        if n["meta"].get("type") == "concept":
            if nid not in registry:
                errors.append(f"{n['path'].relative_to(ROOT)}: concept not in registry.yaml")
            elif sorted(n["meta"].get("aliases") or []) != sorted((registry[nid] or {}).get("aliases") or []):
                errors.append(f"{n['path'].relative_to(ROOT)}: aliases differ from registry.yaml")
            if not any(rel in ("example-of", "supports") for rel, _ in incoming[nid]):
                warnings.append(f"{n['path'].relative_to(ROOT)}: concept with no example-of or supports edge")
        if n["meta"].get("type") != "source" and not incoming[nid] and "## Edges" not in n["body"]:
            warnings.append(f"{n['path'].relative_to(ROOT)}: orphan node")

    for e in errors:
        print("ERROR", e)
    if not quiet:
        for w in warnings:
            print("WARN ", w)
    counts = Counter(n["meta"].get("type") for n in nodes.values())
    print(f"{len(nodes)} nodes {dict(counts)}, {len(registry)} registered concepts: "
          f"{len(errors)} errors, {len(warnings)} warnings")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
