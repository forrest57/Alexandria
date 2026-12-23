---
name: exam
description: Test the wiki against a source's original text and turn the gaps into re-read tasks.
---
# exam

Design: docs/design.md §3.3. One studied source at a time. Files: `exams/<id>/<chunk-id>/`.

Every agent step runs through `python tools/run_agents.py <stage> <id> ...` (headless Sonnet jobs, no MCP; see
docs/design.md §4.1). Rerun the same command to resume after a usage limit.

## Audit (default)

1. `run_agents.py audit <id>`: one packed, no-tools job per body chunk (`auditor-brief.md`; pages and citing nodes
   go in via stdin) → `audit-r0.yaml`: every decision-level point on the pages, marked covered, partial, missing or
   wrong.
2. `python tools/audit_gaps.py <id>` (no tokens) → `gaps-r0.yaml` per chunk: non-covered points with the two nearest
   nodes as hints, plus `link` gaps where a covering node lacks an edge to its concept.
3. `run_agents.py reread <id> --round r1` (gap lines from `gaps-r0.yaml`; the rereader skips gaps a hinted node
   already carries) → `staging/<id>/r1/`, then `check_staging.py` runs. `python tools/merge_staging.py <id> --round
   r1` (decide proposals), then `--apply`; `check_wiki.py` must pass.
4. `run_agents.py audit <id> --round r1` re-audits the reread chunks; `python tools/exam_score.py <id>` prints both
   tables. One reread round is the default; a second only for chunks still below 80%.
5. Sample check: run the chapter exam below on 1–2 chunks (`--chunks`), to catch what the audit can't see (whether
   an answerer can find a note at all).
6. `python tools/check_copy.py <id> exams/<id>` (exit code 1 on a hit; don't pipe it into `tail`), append a line to
   `wiki/log.md` with the scores, then commit.

## Chapter exam (sample check, or on request)

1. `run_agents.py examine <id> --chunks a,b` → `questions.md` + `key.md` (`examiner-brief.md` Part 1). Copy-check.
2. `run_agents.py answer <id> --round r0` (wiki only, `wiki_search.py`) → `answers-r0.md`.
3. `run_agents.py grade <id> --round r0` (fresh jobs, `examiner-brief.md` Part 2) → `grades-r0.yaml`.
4. `exam_score.py <id>`: a chunk passes at ≥ 80% (correct 1, partial 0.5). Below that, reread its gaps as above
   (gap lines come from the grades files when a chunk has no `gaps-*.yaml`).
