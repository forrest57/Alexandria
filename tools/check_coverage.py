"""List body pages of a source that no wiki node cites (what readers may have skipped). See docs/design.md §3.3.

    python tools/check_coverage.py <source-id> [--min 2]

Prints, per body chunk, runs of at least --min consecutive printed pages with no citation, and the share cited.
"""
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_wiki import load_nodes  # noqa: E402
from pick_concepts import page_refs  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def main():
    sid = sys.argv[1]
    least = int(sys.argv[sys.argv.index("--min") + 1]) if "--min" in sys.argv else 2
    nodes, _ = load_nodes()
    cited = set()
    for n in nodes.values():
        if sid in (n["meta"].get("sources") or []) and n["folder_type"] != "source":
            cited |= page_refs(n["body"], sid)
    pages = ROOT / "raw" / sid / "pages"
    total = hit = 0
    for c in yaml.safe_load((ROOT / "raw" / sid / "chunks.yaml").read_text(encoding="utf-8"))["parts"]:
        if c["kind"] != "body":
            continue
        printed = [(pages / f"{i:04}.txt").read_text(encoding="utf-8").split("\n", 1)[0].split("p. ")[-1].rstrip("]")
                   for i in range(c["pdf"][0], c["pdf"][1] + 1)]
        printed = [p for p in printed if p != "-"]
        runs, run = [], []
        for p in printed + [None]:
            if p is not None and p not in cited:
                run.append(p)
            else:
                if len(run) >= least:
                    runs.append(f"{run[0]}–{run[-1]}")
                run = []
        n_hit = sum(p in cited for p in printed)
        total, hit = total + len(printed), hit + n_hit
        if runs:
            print(f"{c['id']:50} {n_hit}/{len(printed)} cited; uncited {', '.join(runs)}")
    print(f"{hit}/{total} body pages cited ({hit / max(total, 1):.0%})")


if __name__ == "__main__":
    main()
