# tools

Run them from the repository root with the virtual environment active (setup: ../README.md). "Model" marks the scripts
that start `claude` jobs and so use tokens.

| Script | Does | Model |
|---|---|---|
| `ingest_pdf.py` | PDF → `raw/<id>/` pages, chunks, index seeds, bibliography, and the source node | |
| `pipeline.py` | `study <id>`: read → check → merge → lint, resumable, stops only for judgment | yes |
| `run_agents.py` | one stage as headless jobs: read, reread, audit, examine, answer, grade | yes |
| `check_staging.py` | checks reader output before the merge | |
| `merge_staging.py` | reports proposed concepts, then merges staging into the wiki | |
| `check_wiki.py` | schema, edge, registry and copy lint | |
| `check_copy.py` | 8-word runs shared with `raw/`, in any file | |
| `check_coverage.py` | body pages no node cites (sources with printed pages) | |
| `wiki_search.py` | hybrid local search, and `--similar` duplicate hints | |
| `audit_gaps.py` | audit results → re-read gaps | |
| `exam_score.py` | score tables | |
| `pick_concepts.py` | ranks a source's concepts by how much links to them | |
| `decision_test.py` | blind test: decisions answered with and without the wiki | yes |
| `usage_report.py` | tokens per stage and per interactive session | |
| `pack_read.py`, `pack_audit.py` | build the packed prompts (used by `run_agents.py`) | |
