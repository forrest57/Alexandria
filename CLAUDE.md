# Alexandria

Turns sources (books, web pages, talk transcripts) into a linked wiki, then compiles that wiki into project-specific
Claude Code skills. Four stages: ingest → study → exam → apply. Full design: docs/design.md.

## Layout

- `raw/` — immutable sources, gitignored. Copyrighted text lives only here.
- `staging/` — reader output waiting for the merge, gitignored.
- `wiki/` — Obsidian vault, one markdown file per node in `concepts/ claims/ parameters/ examples/ sources/`.
  `registry.yaml` holds canonical concepts + aliases; `log.md` is append-only.
- `exams/` — audits, exam questions, answers, grades and gaps per source.
- `lenses/` — one file per target project + goal.
- `tools/` — scripts. `tests/` — pytest, no model calls.
- `.claude/skills/{ingest,study,exam,apply}` — entry points for the stages.

## Hard rules

1. Never commit `raw/`. Never copy source text into the wiki: short paraphrases with page/timestamp refs only.
   No 8+ word run may match the raw text. Verify claims by searching `raw/`.
2. Every edge has evidence (`<source-id> p.N` = printed page; `pdf N` only for sources without printed pages;
   `@mm:ss`, `§heading` or `frames a–b`), or it is dropped. Only `body` chunks in `raw/<id>/chunks.yaml` go to readers.
3. Schema is fixed: nodes `concept | claim | parameter | example | source`; edges
   `supports | contradicts | refines | example-of | depends-on | measured-in`. Add a type only when an existing one
   clearly fails, and record why in docs/design.md.
4. Readers propose new concepts (max 8 per chunk); only the merge pass creates them and edits `registry.yaml`.
5. Don't edit a target project except in an apply run the user asked for. Apply adds at most one pointer line to the
   target's CLAUDE.md.
6. Keep it simple, with descriptive names. Propose design changes and confirm before implementing.
