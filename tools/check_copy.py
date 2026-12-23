"""Find 8+ word runs shared with a source's raw text (CLAUDE.md rule 1) in any files: keys, answers, grades, staging,
reports.

    python tools/check_copy.py <source-id|all> <file-or-dir> [...]

`all` checks against every source in raw/. Directories are searched for *.md and *.yaml. Exit code 1 on any hit.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_wiki import COPY_RUN, raw_ngrams, words  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def copied_runs(text, sids):
    w = words(text)
    runs = {" ".join(w[i:i + COPY_RUN]) for i in range(len(w) - COPY_RUN + 1)}
    return {sid: sorted(runs & raw_ngrams(sid)) for sid in sids if runs & raw_ngrams(sid)}


def files(paths):
    for p in map(Path, paths):
        yield from (sorted(f for ext in ("*.md", "*.yaml") for f in p.rglob(ext)) if p.is_dir() else [p])


def main():
    sid, paths = sys.argv[1], sys.argv[2:]
    sids = sorted(d.name for d in (ROOT / "raw").iterdir() if (d / "pages").is_dir() or (d / "page.md").exists()) if sid == "all" else [sid]
    hits = 0
    for f in files(paths):
        for s, runs in copied_runs(f.read_text(encoding="utf-8"), sids).items():
            hits += len(runs)
            print(f"COPY {f} ({s})")
            for r in runs[:5]:
                print(f"      {r}")
    print(f"{hits} copied runs")
    sys.exit(1 if hits else 0)


if __name__ == "__main__":
    main()
