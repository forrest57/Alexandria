---
name: ingest
description: Ingest a source (PDF, or a web page or transcript saved as text) into raw/ and create its source node in wiki/.
---
# ingest

Design: docs/design.md §3.1. Source id: `<author>-<short-title>-<year>`, lowercase kebab-case. Only ingest files the
user has the right to use.

## PDF (scripted)

1. `python tools/ingest_pdf.py <file.pdf> --id <id> --title "…" --author "…" --year N [--kind paper] [--license "…"]`.
   It copies the PDF to `raw/<id>/`, splits it into pages and writes `chunks.yaml` and the source node. A scan without a
   text layer needs `ocrmypdf` installed.
2. Show the user `raw/<id>/chunks.yaml`: which ranges are `body` (read) and which are not. If the outline was unusable,
   try `--resplit --headings`, or fix the ranges by hand and rerun the command without `--resplit`.
3. Check that printed page numbers are right on two or three pages (`[pdf N | p. X]` against the page itself).

## Web page or transcript (by hand; no script yet)

1. Save the text as `raw/<id>/page.md`. Keep headings; for a talk keep a `[mm:ss]` stamp at each speaker turn.
2. Write `raw/<id>/chunks.yaml`:
   ```yaml
   source_id: <id>
   cite: line          # `line` → §l.N; `timestamp` → @mm:ss; leave out to cite by §heading
   parts:
   - {id: main-argument, kind: body, title: "…", lines: [1, 66]}
   - {id: other-credits, kind: other, title: "…", lines: [67, 80]}
   ```
3. Write `wiki/sources/<id>.md` with the fields in docs/design.md §6 (`kind: web-page`, `chunks`: the body ids).

Finish by running `python tools/check_wiki.py` and adding a line to `wiki/log.md`. Never commit `raw/`.
