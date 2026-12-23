"""Assemble one chapter's packed audit input: the auditor brief, the chapter's pages and every wiki node that cites
them (plus the concepts those nodes link to). See docs/design.md §3.3.

    python tools/pack_audit.py <source-id> <chunk-id>     # print the packed text and its size
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_wiki import load_nodes  # noqa: E402
from pick_concepts import LINK, page_key, page_refs  # noqa: E402
from pack_read import web_text  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BRIEF = ROOT / ".claude/skills/exam/auditor-brief.md"


def pack(sid, chunk, nodes=None):
    nodes = nodes or load_nodes()[0]
    if "lines" in chunk:  # web page: no page numbers to match, and the sources are short, so show every node of it
        note, text = web_text(sid, chunk)
        texts = [note, text]
        hits = [n for n, d in nodes.items() if d["folder_type"] != "source" and sid in (d["meta"].get("sources") or [])]
        return _assemble(chunk, texts, hits, nodes)
    pages_dir = ROOT / "raw" / sid / "pages"
    nums = range(chunk["pdf"][0], chunk["pdf"][1] + 1)
    texts = [(pages_dir / f"{i:04}.txt").read_text(encoding="utf-8") for i in nums]
    printed = {page_key(t.split("\n", 1)[0], i) for t, i in zip(texts, nums)}
    hits = [n for n, d in nodes.items() if d["folder_type"] != "source" and sid in (d["meta"].get("sources") or [])
            and page_refs(d["body"], sid, inline=len(d["meta"].get("sources") or []) == 1) & printed]
    return _assemble(chunk, texts, hits, nodes)


def _assemble(chunk, texts, hits, nodes):
    concepts = {t for n in hits for t in LINK.findall(nodes[n]["body"]) if t in nodes
                and nodes[t]["folder_type"] == "concept"} - set(hits)
    show = sorted(hits) + sorted(concepts)
    body = "\n\n".join(f"### {n} ({nodes[n]['folder_type']})\n{nodes[n]['path'].read_text(encoding='utf-8').strip()}"
                       for n in show)
    return (f"{BRIEF.read_text(encoding='utf-8')}\n\n# Chapter: {chunk['id']}\n\n# Pages\n\n" + "\n\n".join(texts)
            + f"\n\n# Wiki nodes citing these pages ({len(hits)}) and the concepts they link to ({len(concepts)})\n\n"
            + body)


def clean_yaml(reply):
    """The reply should be bare YAML; drop a code fence or leading prose if the model added one."""
    m = re.search(r"```(?:ya?ml)?\n(.*?)```", reply, re.S)
    text = m.group(1) if m else reply
    i = text.find("chapter:")
    return (text[i:] if i >= 0 else text).strip() + "\n"


if __name__ == "__main__":
    import yaml
    sid, cid = sys.argv[1], sys.argv[2]
    parts = yaml.safe_load((ROOT / "raw" / sid / "chunks.yaml").read_text(encoding="utf-8"))["parts"]
    text = pack(sid, next(p for p in parts if p["id"] == cid))
    print(text if "--print" in sys.argv else f"{len(text)} chars, ~{len(text) // 4} tokens")
