"""Turn packed-audit results into reread gaps, and flag findability problems. No tokens. See docs/design.md §3.3.

    python tools/audit_gaps.py <source-id> [--round r0]

For every chapter's `exams/<id>/<chunk>/audit-<round>.yaml`:
- gaps: points marked partial, missing or wrong, each with its pages and the two nearest wiki nodes as `see` hints.
  The audit only sees nodes citing the chapter's own pages, so a "missing" point may live in another chapter's node;
  the rereader opens the hints and skips the gap if one already carries it (embedding scores alone can't tell).
- links: covered or partial points whose covering node doesn't link to the point's concept (the note exists but
  can't be found from that concept). They become `link` gaps: the rereader adds the edge.
Writes `exams/<id>/<chunk>/gaps-<round>.yaml`, which `run_agents.py reread` reads.
"""
import sys
from pathlib import Path

import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_wiki import LINK  # noqa: E402
from wiki_search import embed, load_index  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def main():
    sid = sys.argv[1]
    rnd = sys.argv[sys.argv.index("--round") + 1] if "--round" in sys.argv else "r0"
    nodes, ids, vecs = load_index()
    n_gaps = n_links = 0
    for f in sorted((ROOT / "exams" / sid).glob(f"*/audit-{rnd}.yaml")):
        points = (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("points") or []
        gaps = []
        for p in points:
            node, concept = p.get("node"), str(p.get("concept", ""))
            if p["status"] in ("covered", "partial") and node in nodes and concept in nodes \
                    and node != concept and concept not in LINK.findall(nodes[node]["body"]):
                print(f"LINK {f.parent.name[:30]}: [[{node}]] should link [[{concept}]] ({p['pages']})")
                n_links += 1
                gaps.append({"pages": p["pages"], "status": "link", "concept": concept,
                             "gap": f"Node {node} carries this point but has no edge to {concept}; add one "
                                    f"(reuse the node id, write only the edge).", "see": [node]})
            if p["status"] == "covered":
                continue
            scores = vecs @ embed([p["point"]], query=True)[0]
            see = [ids[j] for j in np.argsort(-scores)[:2]]
            gaps.append({"pages": p["pages"], "status": p["status"], "concept": concept,
                         "gap": p.get("gap") or p["point"], "see": see})
        (f.parent / f"gaps-{rnd}.yaml").write_text(yaml.safe_dump(gaps, allow_unicode=True, sort_keys=False,
                                                                  width=120), encoding="utf-8")
        n_gaps += len(gaps)
        print(f"{f.parent.name:50} {len(points):3} points, {len(gaps):2} gaps")
    print(f"{n_gaps} gaps, {n_links} missing links")


if __name__ == "__main__":
    main()
