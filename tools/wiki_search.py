"""Hybrid local search over wiki/: BM25 + embeddings (bge-small, CPU), fused, then one hop along edges.
See docs/design.md §4.3.

    python tools/wiki_search.py "why do people ignore warnings" [-k 8]
    python tools/wiki_search.py --similar <staging-file-or-node-id>   # nearest registry concepts (merge dedup)

The index (.cache/wiki_index.npz) re-embeds only new or changed nodes, on the next call. Results are pointers:
always open the node files before using what they say.
"""
import hashlib
import math
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_wiki import EDGE, LINK, load_nodes, words  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache"
MODEL = "BAAI/bge-small-en-v1.5"
_model = None


def embed(texts, query=False):
    global _model
    if _model is None:
        from fastembed import TextEmbedding
        _model = TextEmbedding(MODEL, cache_dir=str(CACHE / "models"))
    if query:
        texts = [f"Represent this sentence for searching relevant passages: {t}" for t in texts]
    v = np.array(list(_model.embed(texts)), dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def node_text(n):
    m = n["meta"]
    body = n["body"].split("## Edges")[0]
    return " ".join([m.get("title", ""), " ".join(m.get("aliases") or []), body])[:2000]


def load_index():
    """Vectors are cached per node and keyed by a hash of the node's text: only new or changed nodes are embedded."""
    nodes, _ = load_nodes()
    nodes = {k: v for k, v in nodes.items() if v["folder_type"] != "source"}
    if not nodes:
        sys.exit("the wiki has no notes yet: ingest and study a source first")
    ids = sorted(nodes)
    hashes = [hashlib.sha1(node_text(nodes[i]).encode("utf-8")).hexdigest() for i in ids]
    f = CACHE / "wiki_index.npz"
    cached = {}
    if f.exists():
        d = np.load(f, allow_pickle=False)
        if "hashes" in d:
            cached = dict(zip(d["hashes"], d["vecs"]))
    todo = sorted({h for h in hashes if h not in cached})
    if todo:
        text = {h: node_text(nodes[i]) for i, h in zip(ids, hashes)}
        cached.update(zip(todo, embed([text[h] for h in todo])))
    vecs = np.array([cached[h] for h in hashes], dtype=np.float32)
    if todo or len(cached) != len(set(hashes)):
        CACHE.mkdir(exist_ok=True)
        np.savez(f, hashes=np.array(hashes), vecs=vecs)
    return nodes, ids, vecs


def bm25(query, docs, k1=1.5, b=0.75):
    toks = [Counter(words(d)) for d in docs]
    avg = sum(sum(t.values()) for t in toks) / len(toks)
    df = Counter(w for t in toks for w in t)
    q = set(words(query))
    scores = []
    for t in toks:
        n = sum(t.values())
        s = sum(math.log(1 + (len(toks) - df[w] + 0.5) / (df[w] + 0.5)) * t[w] * (k1 + 1) /
                (t[w] + k1 * (1 - b + b * n / avg)) for w in q if w in t)
        scores.append(s)
    return np.array(scores)


def neighbours(node):
    out = []
    for line in node["body"].splitlines():
        m = EDGE.match(line.strip())
        if m:
            out.append(f"{m.group(1)} {m.group(2)}")
    return out + [f"link {t}" for t in LINK.findall(node["body"].split("## Edges")[0])]


def rank(query, nodes, ids, vecs):
    dense = vecs @ embed([query], query=True)[0]
    sparse = bm25(query, [node_text(nodes[i]) for i in ids])
    fused = Counter()
    for scores in (dense, sparse):
        for r, j in enumerate(np.argsort(-scores)[:50]):
            fused[ids[j]] += 1 / (60 + r)  # reciprocal rank fusion
    return fused


def search(query, k):
    nodes, ids, vecs = load_index()
    fused = rank(query, nodes, ids, vecs)
    hits = [i for i, _ in fused.most_common(k)]
    for i in hits:
        n = nodes[i]
        prose = re.sub(r"\s+", " ", n["body"].split("## Edges")[0]).strip()
        print(f"[{n['folder_type']}] {i} — {n['meta'].get('title', '')}\n    {prose[:220]}")
        nb = [x for x in neighbours(n) if x.split()[-1] not in hits][:6]
        if nb:
            print(f"    edges: {'; '.join(nb)}")


def similar(target, k=5):
    nodes, ids, vecs = load_index()
    concepts = [j for j, i in enumerate(ids) if nodes[i]["folder_type"] == "concept"]
    path = Path(target)
    if path.exists():
        blocks = [b for b in re.split(r"^=====\s*$", path.read_text(encoding="utf-8"), flags=re.M) if b.strip()]
        items = []
        for b in blocks:
            m = re.match(r"^\s*---\n(.*?)\n---\n(.*)$", b.strip() + "\n", re.S)
            meta = yaml.safe_load(m.group(1)) if m else {}
            if meta.get("type") == "concept" and meta.get("id") not in nodes:
                items.append((meta["id"], f"{meta.get('title', '')} {meta.get('summary', '')} {m.group(2)[:800]}"))
    else:
        items = [(target, node_text(nodes[target]))]
    for name, text in items:
        q = embed([text])[0]
        sc = vecs[concepts] @ q
        best = [(ids[concepts[j]], sc[j]) for j in np.argsort(-sc)[:k] if ids[concepts[j]] != name]
        print(f"{name}: " + ", ".join(f"{i} {s:.2f}" for i, s in best))


if __name__ == "__main__":
    if "--similar" in sys.argv:
        similar(sys.argv[sys.argv.index("--similar") + 1])
    else:
        k = int(sys.argv[sys.argv.index("-k") + 1]) if "-k" in sys.argv else 8
        search(" ".join(a for a in sys.argv[1:] if a not in ("-k", str(k))), k)
