"""Ingest one PDF into raw/<id>/ and create its source node. See docs/design.md §3.1.

    python tools/ingest_pdf.py <file.pdf> --id doe-clear-writing-2020 --title "Clear Writing" --author "Jane Doe" --year 2020
    python tools/ingest_pdf.py raw/doe-clear-writing-2020/source.pdf --id doe-clear-writing-2020 --resplit   # re-run

Writes:
    raw/<id>/source.pdf          a copy of the PDF (original name kept in the source node)
    raw/<id>/pages/NNNN.txt      one file per PDF page, first line "[pdf N | p. X]" (X = printed page)
    raw/<id>/chunks.yaml         every page range labelled front|body|notes|bibliography|index|other
    raw/<id>/index_seeds.yaml    index terms + printed pages (suggestions for the merger, not nodes)
    raw/<id>/cited.yaml          parsed bibliography entries
    wiki/sources/<id>.md         source node

chunks.yaml is the editable truth. If it exists it is reused (fix it by hand, then re-run);
pass --resplit to regenerate it from the outline.
"""
import argparse, re, shutil, subprocess, sys
from collections import Counter
from pathlib import Path

import pymupdf
import yaml

ROOT = Path(__file__).resolve().parent.parent
pymupdf.TOOLS.mupdf_display_errors(False)

KINDS = ("front", "body", "notes", "bibliography", "index", "other")
NOTES = re.compile(r"^(end ?notes|notes( and sources)?)$", re.I)
BIBLIO = re.compile(r"^(bibliography|references|works cited|sources|selected bibliography|further reading)$", re.I)
INDEX = re.compile(r"^((subject|name|general) )?index$", re.I)
FRONT = re.compile(r"^(front cover|cover( page)?|half title|title( page)?|copyright( page)?|dedication( page)?|"
                   r"(table of )?contents|list of |praise|foreword|preface|acknowledge?ments?|about the authors?|"
                   r"authors?|table of lenses|note on )", re.I)
OTHER = re.compile(r"^(appendi|online appendix|glossary|about the authors?|acknowledge?ments?|contributors|"
                   r"authors?$|part\b|book\b|back cover)", re.I)
CHAPTERISH = re.compile(r"^(chapter\b|part\b|introduction|prologue|\d+\b)", re.I)
PART = re.compile(r"^(part|book|section)\s+([ivxlc\d]+|one|two|three|four|five|six)\b", re.I)
NOISE = re.compile(r"^\[[ivxlc\d]+\]$", re.I)  # endnote markers like "[xii]"


def slug(text, n=40):
    s = re.sub(r"^(?:(?:chapter|part)\s+[\divxlc]+|\d+)[.:]?\s*", "", text, flags=re.I)
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s[:n].rstrip("-") or "untitled"


def norm(text):
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


# ---------- text layer and printed page numbers ----------

def has_text_layer(doc):
    sample = [doc[i].get_text().strip() for i in range(0, doc.page_count, max(1, doc.page_count // 25))]
    return sorted(len(s) for s in sample)[len(sample) // 2] > 100


def printed_numbers(doc):
    """Printed page label per PDF page (str or None). PDF page labels first, else page-number lines."""
    n = doc.page_count
    labels = [doc[i].get_label() or None for i in range(n)]
    if sum(1 for l in labels if l and l.isdigit()) > n * 0.5:
        return labels
    cands = []
    for i in range(n):
        lines = [l.strip() for l in doc[i].get_text().splitlines() if l.strip()]
        nums = set()
        for l in lines[:3] + lines[-3:]:
            m = re.fullmatch(r"(\d{1,4})", l) or re.match(r"^(\d{1,4})\s+\D", l) or re.search(r"\D\s+(\d{1,4})$", l)
            if m:
                nums.add(int(m.group(1)))
        cands.append({i + 1 - k for k in nums})
    out = []
    for i in range(n):
        window = Counter(o for j in range(max(0, i - 8), min(n, i + 9)) for o in cands[j])
        best = window.most_common(1)
        off = best[0][0] if best and best[0][1] >= 3 else None
        out.append(str(i + 1 - off) if off is not None and i + 1 - off > 0 else None)
    if sum(1 for x in out if x) < n * 0.3:  # a few stray numbers, not page numbering
        return [None] * n
    return out


# ---------- splitting into parts ----------

def toc_tree(doc):
    nodes, stack = [], []
    for lvl, title, page in doc.get_toc():
        title = " ".join(title.split())
        if page < 1 or NOISE.match(title):
            continue
        node = {"title": title, "page": page, "children": []}
        while stack and stack[-1][0] >= lvl:
            stack.pop()
        (stack[-1][1]["children"] if stack else nodes).append(node)
        stack.append((lvl, node))
    return nodes


def relocate(doc, children, start):
    """Children that all share their parent's page (a broken outline): find each title in the page text."""
    page = start
    for c in children:
        key = norm(c["title"])[:30]
        for p in range(page, doc.page_count + 1):
            if key and key in norm(doc[p - 1].get_text()[:600]):
                c["page"] = page = p
                break


def span_of(node, nxt_page):
    return nxt_page - node["page"]


def flatten(doc, nodes, end_page, inherit=None):
    """Pick chunk-level entries: descend into parts, wrappers and very long entries with children.
    Children of a long non-part entry share a "group" so tiny sections can be merged back together."""
    out = []
    for i, n in enumerate(nodes):
        nxt = nodes[i + 1]["page"] if i + 1 < len(nodes) else end_page + 1
        kids, relocated = n["children"], False
        if kids and len({k["page"] for k in kids}) == 1 and kids[0]["page"] == n["page"] and len(kids) > 1:
            relocate(doc, kids, n["page"])
            relocated = True
        chapter_kids = sum(bool(CHAPTERISH.match(k["title"])) for k in kids) >= 3
        long_entry = len(kids) >= 3 and span_of(n, nxt) > 60
        descend = kids and (PART.match(n["title"]) or len(nodes) <= 2 or relocated or chapter_kids or long_entry)
        kind = inherit or ("other" if OTHER.match(n["title"]) and not CHAPTERISH.match(n["title"]) else None)
        if descend:
            head_pages = kids[0]["page"] - n["page"]
            if head_pages > 0:  # a part title page, or an introduction before the first chapter
                out.append({"title": n["title"], "page": n["page"], "sub": [],
                            "kind": kind or ("other" if head_pages <= 4 and len(nodes) > 2 else None)})
            group = n["title"] if long_entry and not (PART.match(n["title"]) or relocated or chapter_kids) else None
            for e in flatten(doc, kids, nxt - 1, kind):
                e.setdefault("group", group)
                out.append(e)
        else:
            out.append({"title": n["title"], "page": n["page"], "sub": kids, "kind": kind})
    return out


def heading_scan(doc):
    """Fallback when the outline is unusable. Headings may sit mid-page, so such a page is shared with the
    previous part ("shared"). Chapter heading: the next chapter number on its own line, then an ALL-CAPS title.
    Back matter: an ALL-CAPS NOTES / REFERENCES / BIBLIOGRAPHY / INDEX line, after the last chapter."""
    out, expect = [], 1
    for i in range(doc.page_count):
        lines = [l.strip() for l in doc[i].get_text().splitlines() if l.strip()]
        found = []
        for j, l in enumerate(lines):
            m = re.fullmatch(r"\W*(?:chapter\s+)?(\d{1,2})", l, re.I)
            nxt = lines[j + 1] if j + 1 < len(lines) else ""
            if m and int(m.group(1)) == expect + len(found) and nxt.isupper() and len(nxt) < 70:
                found.append({"title": f"{m.group(1)} {nxt}", "page": i + 1, "sub": [], "shared": j > 1})
        if len(found) == 1:  # several on one page = the contents page
            out.extend(found)
            expect += 1
        for j, l in enumerate(lines):
            if expect > 1 and l.isupper() and (NOTES.match(l) or BIBLIO.match(l) or INDEX.match(l)) \
                    and not any(e["title"] == l.title() for e in out):
                out.append({"title": l.title(), "page": i + 1, "sub": [], "shared": j > 1})
    return out


def label(entries, end_page):
    first_ch = next((i for i, e in enumerate(entries) if CHAPTERISH.match(e["title"]) and not FRONT.match(e["title"])),
                    0)
    appendices = False
    for i, e in enumerate(entries):
        if i + 1 < len(entries):
            e["end"] = entries[i + 1]["page"] - (0 if entries[i + 1].get("shared") else 1)
        else:
            e["end"] = end_page
        t = e["title"]
        if i < first_ch and FRONT.match(t):
            e["kind"] = "front"
        elif e.get("kind"):
            pass
        elif INDEX.match(t):
            e["kind"] = "index"
        elif BIBLIO.match(t):
            e["kind"] = "bibliography"
        elif NOTES.match(t):
            e["kind"] = "notes"
        elif i < first_ch:
            e["kind"] = "front" if FRONT.match(t) or e["end"] - e["page"] < 3 else "body"
        elif PART.match(t) or OTHER.match(t) or appendices:
            e["kind"] = "other"
        else:
            e["kind"] = "body"
        if t.lower() in ("appendices", "appendix") and e["end"] - e["page"] < 3:  # a divider: what follows is appendix
            appendices = True
    return entries


def merge_small(entries, min_pages=12):
    """Merge consecutive body sections from the same long entry until each chunk has min_pages."""
    out = []
    for e in entries:
        prev = out[-1] if out else None
        if (prev and e["kind"] == prev["kind"] == "body" and e.get("group") and e["group"] == prev.get("group")
                and prev["end"] - prev["page"] + 1 < min_pages):
            prev["end"] = e["end"]
            prev["title"] += " + " + e["title"]
        else:
            out.append(e)
    return out


def split_parts(doc, printed, kind="book", headings=False):
    n = doc.page_count
    entries = heading_scan(doc) if headings else flatten(doc, toc_tree(doc), n)
    entries = [e for e in entries if e["page"] <= n]
    entries.sort(key=lambda e: e["page"])
    entries = [e for i, e in enumerate(entries) if i + 1 == len(entries) or entries[i + 1]["page"] > e["page"]
               or e["sub"]]  # drop zero-length duplicates
    warnings = []
    if len(entries) < 4:
        warnings.append("outline unusable: one body part, split by hand")
        entries = [{"title": "whole document", "page": 1, "sub": []}]
    if entries[0]["page"] > 1:
        entries.insert(0, {"title": "cover and front pages", "page": 1, "sub": [], "kind": "front"})
    entries = merge_small(label(entries, n))
    if kind == "paper":  # a paper is read as one chunk
        first = next((i for i, e in enumerate(entries) if e["kind"] == "body"), None)
        if first is not None:  # merge up to the back matter; anything after it (e.g. a ludography) is "other"
            stop = next((i for i in range(first, len(entries))
                         if entries[i]["kind"] in ("notes", "bibliography", "index")), len(entries))
            entries[first]["end"], entries[first]["title"] = entries[stop - 1]["end"], "full text"
            entries = entries[:first + 1] + entries[stop:]
            for e in entries[first + 1:]:
                if e["kind"] == "body":
                    e["kind"] = "other"
    parts, k = [], 0
    for e in entries:
        if e["kind"] == "body":
            k += 1
            num = re.match(r"^(?:chapter\s+)?(\d{1,2})\b", e["title"], re.I)
            pid = f"ch{int(num.group(1)):02d}-{slug(e['title'])}" if num else slug(e["title"])
        else:
            pid = f"{e['kind']}-{slug(e['title'], 25)}"
        part = {"id": pid, "kind": e["kind"], "title": e["title"], "pdf": [e["page"], e["end"]],
                "printed": [printed[e["page"] - 1], printed[e["end"] - 1]]}
        # notes or references at the end of a chapter, listed as sub-entries in the outline
        for j, s in enumerate(e["sub"]):
            if NOTES.match(s["title"]) or BIBLIO.match(s["title"]):
                s_end = e["sub"][j + 1]["page"] - 1 if j + 1 < len(e["sub"]) else e["end"]
                key = "notes" if NOTES.match(s["title"]) else "references"
                part.setdefault(key, []).append({"pdf": [s["page"], s_end]})
        parts.append(part)
    seen = Counter(p["id"] for p in parts)
    for p in parts:
        if seen[p["id"]] > 1:
            p["id"] += f"-p{p['pdf'][0]}"
    attach_endnotes(doc, parts, warnings)
    return parts, warnings


def attach_endnotes(doc, parts, warnings):
    """Split back-of-book notes at chapter headings ("CHAPTER 2: ..." or the chapter's short title),
    searching forward only, and attach each range to its body chunk."""
    body = [p for p in parts if p["kind"] == "body"]
    for notes in [p for p in parts if p["kind"] == "notes"]:
        a, b = notes["pdf"]
        lines = [(p, l.strip()) for p in range(a, b + 1) for l in doc[p - 1].get_text().splitlines() if l.strip()]
        hits, pos = [], 0
        for ch in body:
            m = re.match(r"^(?:chapter\s+)?(\d+)\b", ch["title"], re.I)
            short = norm(re.sub(r"^(chapter\s+)?\d+[.:]?\s+", "", ch["title"], flags=re.I).split(":")[0])[:25]
            for k in range(pos, len(lines)):
                p, l = lines[k]
                if len(l) > 80:
                    continue
                by_number = m and re.match(rf"^chapter\s+{m.group(1)}(\s*[:.]\s*\S|$)", l, re.I)
                by_title = short and norm(l).startswith(short) and len(norm(l)) <= len(short) + 40
                if by_number or by_title:
                    hits.append((p, ch))
                    pos = k + 1
                    break
        if not hits:
            warnings.append(f"{notes['id']}: endnotes not split by chapter")
            continue
        for i, (p, ch) in enumerate(hits):
            end = hits[i + 1][0] if i + 1 < len(hits) else b
            ch.setdefault("notes", []).append({"pdf": [p, end]})
        notes["split_into"] = len(hits)


# ---------- index and bibliography ----------

LOC = re.compile(r"\s*,\s*((?:(?:see also|see)\s+[^,]+|[ivxlc]+|\d+(?:\s*[–-]\s*\d+)?n?\d*)\s*(?:,\s*|$))+$", re.I)


def index_lines(page):
    """Lines with their x position, grouped by column, top to bottom."""
    width, lines = page.rect.width, []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = " ".join("".join(s["text"] for s in line["spans"]).split())
            if text:
                x, y = line["bbox"][0], line["bbox"][1]
                lines.append((x >= width / 2, y, x, text))
    lines.sort()
    return lines


def parse_index(doc, a, b):
    seeds, head = [], None
    for p in range(a, b + 1):
        lines = index_lines(doc[p - 1])
        left = {}
        for col, _, x, _ in lines:
            left[col] = min(left.get(col, x), x)
        for col, _, x, text in lines:
            if re.fullmatch(r"[A-Z]|index|\d+", text, re.I):
                continue
            m = LOC.search(text)
            term = text[:m.start()].strip(" ,") if m else text.strip(" ,")
            locs = m.group(0) if m else ""
            pages = re.findall(r"(?<![\w])(\d+(?:\s*[–-]\s*\d+)?|[ivxlc]+)(?=\s*(?:,|$))", locs)
            pages = [re.sub(r"\s+", "", x) for x in pages]
            see = re.findall(r"see(?: also)?\s+([^,]+)", text, re.I)
            if x > left[col] + 4 and head is not None:
                head.setdefault("sub", []).append({"term": term, "pages": pages})
            elif not term and head is not None:  # wrapped locator line
                head["pages"] += pages
            else:
                head = {"term": term, "pages": pages}
                seeds.append(head)
            if see:
                head.setdefault("see", []).extend(s.strip() for s in see)
    return seeds


ENTRY_START = re.compile(r"^(———|—+\.|\[?\d{1,3}[\].]\s|[A-Z][\w'’\-]+(?: [A-Z][\w'’\-.]+)*, [A-Z].{0,80}?\b(1[89]\d\d|20\d\d))")


def parse_bibliography(doc, ranges):
    entries, cur = [], None
    for a, b in ranges:
        for p in range(a, b + 1):
            lines = doc[p - 1].get_text().splitlines()
            if p == a:  # the list may start mid-page: skip to its heading
                head = next((k for k, l in enumerate(lines) if BIBLIO.match(l.strip())), -1)
                if head < len(lines) - 3:  # a heading at the very end is a running head, not the start
                    lines = lines[head + 1:]
            for line in lines:
                line = line.strip()
                if not line or re.fullmatch(r"\d+|references|bibliography", line, re.I):
                    continue
                chicago = cur and cur[-1].endswith(".") and re.match(r"^[A-Z][\w'’\-]+, [A-Z]", line)
                if ENTRY_START.match(line) or chicago or cur is None:
                    cur = [line]
                    entries.append(cur)
                else:
                    cur.append(line)
    out, last_authors = [], None
    for lines in entries:
        text = " ".join(" ".join(lines).split())
        text = re.sub(r"^\[?\d{1,3}[\].]\s*", "", text)
        m = re.search(r"\b(1[89]\d\d|20\d\d)[a-z]?\b", text)
        cut = min(x for x in (m.start() if m else len(text), text.find("“") % (len(text) + 1)) if x >= 0)
        authors = text[:cut].strip(" .,(") or None
        if authors and authors.startswith("—"):
            authors = last_authors
        last_authors = authors or last_authors
        q = re.search(r"[“\"](.+?)[”\"]", text)
        rest = re.sub(r"^\W*(1[89]\d\d|20\d\d)[a-z]?\W*", "", text[cut:])
        title = q.group(1) if q else rest.split(". ")[0]
        out.append({"authors": authors, "year": int(m.group(1)) if m else None, "title": title.strip(" .,")[:200],
                    "text": text[:400]})
    return out


# ---------- main ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--id", required=True)
    ap.add_argument("--title")
    ap.add_argument("--author")
    ap.add_argument("--year", type=int)
    ap.add_argument("--kind", choices=["book", "paper"])
    ap.add_argument("--license", default=None, help="licence line for the source node")
    ap.add_argument("--resplit", action="store_true", help="regenerate chunks.yaml from the outline")
    ap.add_argument("--headings", action="store_true", help="split by chapter headings in the text, not the outline")
    args = ap.parse_args()

    out = ROOT / "raw" / args.id
    out.mkdir(parents=True, exist_ok=True)
    src, pdf = Path(args.pdf), out / "source.pdf"
    original_name = src.name
    if src.resolve() != pdf.resolve():
        shutil.copy2(src, pdf)
    node = ROOT / "wiki" / "sources" / f"{args.id}.md"
    if node.exists():  # re-run: keep the recorded original name and metadata unless overridden
        old = yaml.safe_load(node.read_text(encoding="utf-8").split("---")[1])
        if original_name == "source.pdf":
            original_name = old["original_filename"]
        for key in ("title", "author", "year", "kind", "license"):
            if getattr(args, key) is None:
                setattr(args, key, old[key])
    if None in (args.title, args.author, args.year):
        sys.exit("--title, --author and --year are required on first ingest")
    args.kind = args.kind or "book"
    args.license = args.license or "copyrighted; text stays in raw/"

    doc = pymupdf.open(pdf)
    ocr = False
    if not has_text_layer(doc):
        if not shutil.which("ocrmypdf"):
            sys.exit(f"{args.id}: no text layer and ocrmypdf is not installed")
        ocred = out / "source.ocr.pdf"
        subprocess.run(["ocrmypdf", "--skip-text", str(pdf), str(ocred)], check=True)
        doc, ocr = pymupdf.open(ocred), True

    printed = printed_numbers(doc)
    pages_dir = out / "pages"
    pages_dir.mkdir(exist_ok=True)
    for i in range(doc.page_count):
        (pages_dir / f"{i + 1:04d}.txt").write_text(f"[pdf {i + 1} | p. {printed[i] or '-'}]\n" + doc[i].get_text(),
                                                   encoding="utf-8")

    chunks_file = out / "chunks.yaml"
    if chunks_file.exists() and not args.resplit:
        chunks = yaml.safe_load(chunks_file.read_text(encoding="utf-8"))
        parts, warnings = chunks["parts"], chunks.get("warnings", [])
    else:
        parts, warnings = split_parts(doc, printed, args.kind, args.headings)
        chunks = {"source_id": args.id, "pdf_pages": doc.page_count, "parts": parts, "warnings": warnings}
        chunks_file.write_text(yaml.safe_dump(chunks, sort_keys=False, allow_unicode=True, width=120),
                               encoding="utf-8")

    for p in parts:  # fill printed numbers for hand-edited ranges
        for r in [p] + p.get("notes", []) + p.get("references", []):
            r["printed"] = [printed[r["pdf"][0] - 1], printed[r["pdf"][1] - 1]]

    seeds = [s for p in parts if p["kind"] == "index" for s in parse_index(doc, *p["pdf"])]
    (out / "index_seeds.yaml").write_text(yaml.safe_dump(seeds, sort_keys=False, allow_unicode=True, width=120),
                                          encoding="utf-8")
    bib_ranges = [tuple(p["pdf"]) for p in parts if p["kind"] == "bibliography"]
    bib_ranges += [tuple(r["pdf"]) for p in parts for r in p.get("references", [])]
    cited = parse_bibliography(doc, bib_ranges)
    (out / "cited.yaml").write_text(yaml.safe_dump(cited, sort_keys=False, allow_unicode=True, width=120),
                                    encoding="utf-8")

    body = [p for p in parts if p["kind"] == "body"]
    node.parent.mkdir(parents=True, exist_ok=True)
    node.write_text(
        "---\n" + yaml.safe_dump({
            "id": args.id, "type": "source", "title": args.title, "kind": args.kind, "author": args.author,
            "year": args.year, "license": args.license, "raw_path": f"raw/{args.id}/",
            "original_filename": original_name, "chunks": [p["id"] for p in body], "status": "ingested",
        }, sort_keys=False, allow_unicode=True, width=120) + "---\n"
        f"{args.author}, *{args.title}* ({args.year}). {doc.page_count} PDF pages, {len(body)} body chunks.\n",
        encoding="utf-8")

    offsets = Counter(i + 1 - int(x) for i, x in enumerate(printed) if x and x.isdigit())
    summary = {
        "id": args.id, "pages": doc.page_count, "text": "ocr" if ocr else "text", "outline": len(doc.get_toc()),
        "printed_offset": offsets.most_common(3), "body_chunks": len(body),
        "parts": {k: [p["pdf"] for p in parts if p["kind"] == k] for k in KINDS if k != "body"},
        "chapter_notes": sum(1 for p in body if p.get("notes")), "index_seeds": len(seeds), "cited": len(cited),
        "warnings": warnings,
    }
    print(yaml.safe_dump(summary, sort_keys=False, default_flow_style=None, width=200))


if __name__ == "__main__":
    main()
