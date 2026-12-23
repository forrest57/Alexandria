"""Rank a source's concepts for the concept audit, with the nodes and pages each one rests on. See
docs/design.md §3.3.

    python tools/pick_concepts.py <source-id> [--top 20] [--ids]

Weight = number of this source's claims, examples and parameters that link to the concept + number of sources on
the concept. `--ids` prints only a comma-separated id list.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_wiki import load_nodes  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LINK = re.compile(r"\[\[([^\]|]+)\]\]")


def page_key(first_line, n):
    """Key of a page file: its printed page X from `[pdf N | p. X]`, or `pdfN` when it has none (X is `-`)."""
    x = first_line.split("p. ")[-1].rstrip("]").strip()
    return x if x and x != "-" else f"pdf{n}"


def page_refs(text, sid, inline=True):
    """Pages cited in a node: edge evidence for this source, plus inline (p. N) / (pp. a–b) refs unless the
    node has several sources (then inline refs may be another book's). `pdf N` refs (sources without printed
    pages) come back as `pdfN`, matching page_key."""
    found = set()
    for m in re.finditer(rf"{re.escape(sid)} pdf\s*([0-9]+)(?:[–-]([0-9]+))?", text):
        found |= {f"pdf{p}" for p in expand(m.group(1), m.group(2))}
    for m in re.finditer(r"\(([^)]*pdf[^)]*)\)", text if inline else ""):
        for a, b in re.findall(r"pdf\s*([0-9]+)(?:\s*[–-]\s*([0-9]+))?", m.group(1)):
            found |= {f"pdf{p}" for p in expand(a, b or None)}
    for m in re.finditer(rf"{re.escape(sid)} pp?\.\s*([0-9ivxlc]+)(?:[–-]([0-9]+))?", text):
        found |= expand(m.group(1), m.group(2))
    for m in re.finditer(r"\(pp?\.\s*([^)]*)\)", text if inline else ""):
        for part in m.group(1).split(","):
            r = re.match(r"\s*([0-9]+)(?:\s*[–-]\s*([0-9]+))?", part)
            if r:
                found |= expand(r.group(1), r.group(2))
    return found


def expand(a, b):
    if not a.isdigit():
        return {a}
    return {str(p) for p in range(int(a), int(b or a) + 1)} if not b or int(b) - int(a) < 30 else {a}


def pdf_pages(sid, printed):
    """Page-file numbers for a set of printed pages, plus one page either side (body text only spills over)."""
    files = sorted((ROOT / "raw" / sid / "pages").glob("*.txt"))
    by_printed = {page_key(f.read_text(encoding="utf-8").split("\n", 1)[0], int(f.stem)): int(f.stem) for f in files}
    hit = {by_printed[p] for p in printed if p in by_printed}
    return sorted({n + d for n in hit for d in (-1, 0, 1) if 1 <= n + d <= len(files)})


def concepts_for(sid):
    nodes, _ = load_nodes()
    out = {}
    for cid, c in nodes.items():
        if c["folder_type"] != "concept" or sid not in (c["meta"].get("sources") or []):
            continue
        linked = [n for n, d in nodes.items() if d["folder_type"] in ("claim", "example", "parameter")
                  and sid in (d["meta"].get("sources") or []) and cid in LINK.findall(d["body"].split("## Edges")[-1])]
        pages = page_refs(c["body"], sid, inline=len(c["meta"].get("sources") or []) == 1)
        for n in linked:
            pages |= page_refs(nodes[n]["body"], sid)
        out[cid] = {"weight": len(linked) + len(c["meta"].get("sources") or []),
                    "files": [c["path"].relative_to(ROOT).as_posix()]
                    + [nodes[n]["path"].relative_to(ROOT).as_posix() for n in linked],
                    "pages": sorted(pages, key=lambda p: (not p.isdigit(), int(p) if p.isdigit() else 0, p))}
    return out


def main():
    sid = sys.argv[1]
    top = int(sys.argv[sys.argv.index("--top") + 1]) if "--top" in sys.argv else 20
    ranked = sorted(concepts_for(sid).items(), key=lambda kv: -kv[1]["weight"])[:top]
    if "--ids" in sys.argv:
        print(",".join(cid for cid, _ in ranked))
        return
    for cid, c in ranked:
        print(f"{c['weight']:3} {cid:45} {len(c['files']) - 1:3} nodes, pages {','.join(c['pages'])}")


if __name__ == "__main__":
    main()
