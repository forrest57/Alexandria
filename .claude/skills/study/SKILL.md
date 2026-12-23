---
name: study
description: Study an ingested source into wiki/ with parallel reader subagents and a merge pass.
---
# study

Design: docs/design.md §3.2 and §6. One source at a time; ask the user which one.

Run `python tools/pipeline.py study <id>` and rerun it after each stop: it does steps 2-4 below by itself and stops
(reason in `staging/<id>/STATUS.md`) only for step 1, staging fixes, merge decisions and lint errors. The steps
below say what to do at each stop.

1. **Seed the registry** (first study of a source with an index): pick concept-like terms from
   `raw/<id>/index_seeds.yaml`, skipping people, places, products and works. Write them to `wiki/registry.yaml` with `seed: true`,
   using index "see" references as aliases. The merge removes seeds no reader used. Then create the empty file
   `staging/<id>/seeded`.
2. **Readers:** `python tools/run_agents.py read <id>`: packed headless Sonnet jobs, one per `body` chunk, 6 in
   parallel (brief, registry and pages on stdin, no tools; `tools/pack_read.py`), each following `reader-brief.md`;
   the reply is saved as `staging/<id>/<chunk-id>.md`. Rerun the same command to resume after
   a usage limit (finished chunks are skipped). It ends by running `tools/check_staging.py <id>`: fix every reported
   problem (reword copied runs by hand) and rerun the check until it is clean.
3. **Merge** (main thread):
   - `python tools/merge_staging.py <id>` reports proposals and problems and writes `staging/<id>/decisions.yaml`.
   - Decide each proposal (`accept | merge <target> | refine <target>`). For duplicate hints run
     `python tools/wiki_search.py --similar staging/<id>/<chunk-id>.md` (hints only; read the nodes before merging).
   - Delete the `# UNREVIEWED` first line of decisions.yaml when every entry is decided.
   - `python tools/merge_staging.py <id> --apply` writes the nodes, registry and log line.
4. **Lint:** `python tools/check_wiki.py`. Fix every error, rewording copied runs by hand. Condense concept bodies
   that grew long.
5. Commit.
