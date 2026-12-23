# Alexandria

Turn books, papers, articles and talks into a linked wiki that Claude Code can use, check that wiki against the
originals, and compile it into skills for your own project.

```
ingest ──▶ study ──▶ exam ──▶ apply
 source     wiki     what did   a skill and a critic agent
 to text    notes    we miss?   in your project
                │        │
                └◀───────┘  re-read the gaps
```

- **Every link has evidence.** An edge between two notes cites a page, timestamp or heading, or it is dropped.
- **The wiki gets examined.** An auditor compares it with the original pages. What it missed goes back to be re-read.
- **No copied text.** A lint fails on any run of 8 or more words shared with the source.
- **Plain files.** Markdown and YAML, readable in Obsidian, diffable in git. No database.

It builds on Karpathy's [LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) pattern.

## Status

Early, and built for one person's use. Know this before you start:

- **PDFs have an ingest script. Web pages and transcripts are prepared by hand.** See the
  [ingest skill](.claude/skills/ingest/SKILL.md).
- **It works for any field, but the current prompts have only been run on one short test text.** They suit sources that
  argue for ways of doing things. Reference manuals and fiction fit poorly.
- **Exam scores measure coverage, not usefulness.** A high score means the wiki carries what the source says. Whether it
  improves your decisions is a separate question, and `tools/decision_test.py` is a blind test for it.
- **It uses tokens.** Reading and auditing run one Claude job per chapter.

## Setup

You need Python 3.11+ and [Claude Code](https://claude.com/claude-code), signed in, with `claude` on your PATH.

```
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # macOS, Linux
pip install -r tools/requirements.txt
```

Keep the environment active when you run the tools. The first search downloads a small embedding model into `.cache/`.

## Use it

It comes with no knowledge: `wiki/` is empty until you study your own sources. [docs/design.md](docs/design.md) §6 shows
what a note looks like.

1. **Ingest.** `python tools/ingest_pdf.py book.pdf --id doe-clear-writing-2020 --title "Clear Writing" --author "Jane Doe" --year 2020`,
   then check the chapter ranges in `raw/<id>/chunks.yaml`.
2. **Study.** `python tools/pipeline.py study <id>`. It stops when it needs you, mostly to decide which proposed concepts
   are new. Rerun it to continue.
3. **Exam.** `python tools/run_agents.py audit <id>`, then `audit_gaps.py` and `exam_score.py`.
4. **Apply.** Copy [the example lens](lenses/example-setup-guide.md), fill it in, and ask Claude Code to apply it.

In Claude Code, `/ingest`, `/study`, `/exam` and `/apply` walk through each stage.

## Copyright

Use sources you have the right to use. `raw/` is gitignored so the text stays on your machine. The copy check catches
copied sentences, not every legal problem: detailed notes on a whole book can still raise questions if you publish them.

## Development

```
pip install -r requirements-dev.txt
python -m pytest
```

The tests call no model and no network. The design, and the reasons behind it, are in [docs/design.md](docs/design.md).

## License

[MIT](LICENSE).
