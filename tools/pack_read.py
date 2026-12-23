"""Assemble a packed reader or re-reader job: everything the job needs goes into one prompt, so `claude -p` runs
once with no tools instead of opening page files turn by turn (each turn re-reads the whole context).

    python tools/pack_read.py <source-id> <chunk-id> [--round r1]   # print the size; --print prints the text

Read: brief + registry (ids, aliases, summaries) + the chunk's pages and endnote pages.
Re-read: brief + registry + gap lines + the pages each gap cites (one page either side) + the hinted nodes' text.
Web-page chunks (`lines:` in chunks.yaml) get the chunk's whole text in both modes.
"""
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pick_concepts import pdf_pages  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BRIEF = ROOT / ".claude/skills/study/reader-brief.md"
PAGE_NUM = re.compile(r"\d+")


def registry_text():
    reg = yaml.safe_load((ROOT / "wiki/registry.yaml").read_text(encoding="utf-8"))
    return "\n".join(f"{k}" + (f" ({'; '.join(map(str, v.get('aliases') or []))})" if v.get("aliases") else "")
                     + f": {v.get('summary', '')}" for k, v in reg.items())


def page_files(sid, numbers):
    d = ROOT / "raw" / sid / "pages"
    return "\n\n".join((d / f"{n:04}.txt").read_text(encoding="utf-8") for n in numbers if (d / f"{n:04}.txt").exists())


def ranges(spec):
    """'12-14, 20' -> [12, 13, 14, 20] (notes ranges in chunks.yaml)."""
    out = []
    for part in str(spec or "").replace("–", "-").split(","):
        nums = [int(x) for x in PAGE_NUM.findall(part)]
        if nums:
            out += list(range(nums[0], nums[-1] + 1))
    return out


def printed_pages(text):
    """'pp. 84–85, 100' -> {'84', '85', '100'}; 'pdf 84–85' -> {'pdf84', 'pdf85'} (sources without printed pages)."""
    out = set()
    for pdf, a, b in re.findall(r"(pdf\s*)?(\d+)(?:\s*[–-]\s*(?:pdf\s*)?(\d+))?", str(text)):
        out |= {("pdf" if pdf else "") + str(p) for p in range(int(a), int(b or a) + 1)}
    return out


WEB_NOTE = ("This source is a web page, not a PDF: the text below is lines {a}-{b} of raw/{sid}/page.md, and it has "
            "no page numbers. Wherever the brief says to cite a page, cite the nearest heading above the text instead "
            "(the closest `##` section or `####` example heading, without the #s): prose ends with "
            "`(\u00a7Heading)` and edges end with `\u2014 {sid} \u00a7Heading`. Figures (`![...](img/...)`) are images "
            "you cannot see; use only what the text and alt text say about them.")


CITE_NOTES = {  # chunks.yaml `cite:` for pages without usable headings
    "line": ("This source is a web page without headings: the text below is lines {a}-{b} of raw/{sid}/page.md, each "
             "prefixed with its line number `[l.N]`. Wherever the brief says to cite a page, cite the line instead: "
             "prose ends with `(\u00a7l.N)` or `(\u00a7l.N\u2013M)` and edges end with `\u2014 {sid} \u00a7l.N`. "
             "Text marked as an editor's or translator's note, or an image caption, is not the author's claim."),
    "timestamp": ("This source is a talk or podcast transcript: the text below is lines {a}-{b} of raw/{sid}/page.md. "
                  "Wherever the brief says to cite a page, cite the timestamp of the speaker turn (`[mm:ss]` or "
                  "`[hh:mm:ss]` at its start, written as @mm:ss or @h:mm:ss): prose ends with `(@mm:ss)` and edges end "
                  "with `\u2014 {sid} @mm:ss`. Only the guest's statements are the source's claims."),
}


def web_text(sid, chunk):
    """The cite note and the chunk's lines of raw/<sid>/page.md (line-prefixed when chunks.yaml says `cite: line`)."""
    a, b = chunk["lines"]
    lines = (ROOT / "raw" / sid / "page.md").read_text(encoding="utf-8").splitlines()[a - 1:b]
    cite = yaml.safe_load((ROOT / "raw" / sid / "chunks.yaml").read_text(encoding="utf-8")).get("cite")
    if cite == "line":
        lines = [f"[l.{a + i}] {line}" for i, line in enumerate(lines)]
    return CITE_NOTES.get(cite, WEB_NOTE).format(a=a, b=b, sid=sid), "\n".join(lines)


def hinted_nodes(gaps):
    paths = {f.stem: f for f in (ROOT / "wiki").glob("*/*.md")}
    hinted = sorted({s for g in gaps for s in g.get("see") or [] if s in paths})
    return "\n\n".join(f"### {n}\n{paths[n].read_text(encoding='utf-8')}" for n in hinted)


def gap_lines(gaps):
    return "\n".join(f"- {g['pages']} ({g['status']}, concept {g['concept']}): {g['gap']} [first check whether these "
                     f"nodes already carry it; if so, skip: {', '.join(g.get('see') or [])}]" for g in gaps)


def pack_web(sid, chunk, title, gaps=None, rnd=None):
    a, b = chunk["lines"]
    note, text = web_text(sid, chunk)
    fill = f"source_id={sid}, title=\"{title}\", chunk_id={chunk['id']}, lines={a}-{b}, notes_ranges=none"
    head = [BRIEF.read_text(encoding="utf-8"), "# Packed job",
            f"Fill-ins: {fill}" + (f", round={rnd} (Re-read mode)" if gaps else " (normal mode)") + ".",
            "Everything you may read is below: the registry and the text" + (", plus the wiki nodes the gaps hint at"
                                                                            if gaps else "") + ". You have no tools. "
            "Reply with the full content of the staging file only (node blocks separated by `=====` lines), "
            "nothing before or after it; it is saved as the staging file.",
            "# Registry (id (aliases): summary)", registry_text(), note]
    if not gaps:
        return "\n\n".join(head + ["# Text", text])
    return "\n\n".join(head + ["# Gaps", gap_lines(gaps), "# Text", text, "# Hinted wiki nodes", hinted_nodes(gaps)])


def pack(sid, chunk, title, gaps=None, rnd=None):
    if "lines" in chunk:
        return pack_web(sid, chunk, title, gaps, rnd)
    fill = (f"source_id={sid}, title=\"{title}\", chunk_id={chunk['id']}, pdf_from={chunk['pdf'][0]}, "
            f"pdf_to={chunk['pdf'][1]}, notes_ranges={chunk.get('notes') or 'none'}")
    head = [BRIEF.read_text(encoding="utf-8"), "# Packed job",
            f"Fill-ins: {fill}" + (f", round={rnd} (Re-read mode)" if gaps else " (normal mode)") + ".",
            "Everything you may read is below: the registry and the pages" + (", plus the wiki nodes the gaps hint at"
                                                                             if gaps else "") + ". You have no tools. "
            "Reply with the full content of the staging file only (node blocks separated by `=====` lines), "
            "nothing before or after it; it is saved as the staging file.",
            "# Registry (id (aliases): summary)", registry_text()]
    if not gaps:
        nums = list(range(chunk["pdf"][0], chunk["pdf"][1] + 1)) + ranges(chunk.get("notes"))
        return "\n\n".join(head + ["# Pages", page_files(sid, nums)])
    printed = set().union(*(printed_pages(g["pages"]) for g in gaps))
    nums = [n for n in pdf_pages(sid, printed) if chunk["pdf"][0] - 1 <= n <= chunk["pdf"][1] + 1]
    return "\n\n".join(head + ["# Gaps", gap_lines(gaps), "# Pages", page_files(sid, nums),
                               "# Hinted wiki nodes", hinted_nodes(gaps)])


def clean_md(reply):
    """The reply should be the bare staging file; drop a code fence or leading prose if the model added one."""
    m = re.search(r"```(?:markdown|md)?\n(.*?)```", reply, re.S)
    text = m.group(1) if m and "\n---\n" in m.group(1) else reply
    i = text.find("---")
    return (text[i:] if i >= 0 else text).strip() + "\n"


if __name__ == "__main__":
    sid, cid = sys.argv[1], sys.argv[2]
    rnd = sys.argv[sys.argv.index("--round") + 1] if "--round" in sys.argv else None
    parts = yaml.safe_load((ROOT / "raw" / sid / "chunks.yaml").read_text(encoding="utf-8"))["parts"]
    title = yaml.safe_load((ROOT / "wiki/sources" / f"{sid}.md").read_text(encoding="utf-8").split("---")[1])["title"]
    chunk = next(p for p in parts if p["id"] == cid)
    gaps = None
    if rnd:
        f = ROOT / "exams" / sid / cid / f"gaps-r{int(rnd[1:]) - 1}.yaml"
        gaps = yaml.safe_load(f.read_text(encoding="utf-8"))
    text = pack(sid, chunk, title, gaps, rnd)
    print(text if "--print" in sys.argv else f"{len(text)} chars, ~{len(text) // 4} tokens")
