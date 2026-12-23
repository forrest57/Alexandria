---
name: apply
description: Compile wiki knowledge through a lens into a skill and evals in a target project, plus one wiki-searching critic agent per target.
---
# apply

Design: docs/design.md §3.4. One run = one lens (`lenses/<lens-id>.md`). Writes into the target **only when the user
asked for this apply run**; otherwise stop and ask. Run on Opus.

## Steps

1. **Read the lens** (front matter: `target`, `wiki_path`, `skill`, `seed_concepts`) and the target's
   `CLAUDE.md` plus the target docs the lens names. List the target's constraints (platform, audience, budget,
   conventions, doc-sync rules) in a few lines; the skill must respect them.
2. **Select nodes.** Open each seed concept, follow its edges 1–2 hops, and search for more with
   `python tools/wiki_search.py "<query>"` and `rg` over `wiki/`. Prefer `parameter` nodes (values with
   ranges), claims with `contradicts` edges, and examples close to the target's own situation. Read node files, not only
   search hits.
3. **Write `<skill>/SKILL.md`** (under ~250 lines): front matter `name: <lens-id>` and a description that says when to
   load it. Body: rules, default values with ranges, when-not-to notes, adapted to the target's
   constraints. Every rule cites its node ids, e.g. `(wiki: <node-id>)`. End with a short "Dig deeper"
   section: the wiki path, the search command with an absolute path, and that `wiki/` is read-only and `raw/` is
   never read.
4. **Critic (once per target).** If `<target>/.claude/agents/<target>-critic.md` doesn't exist, write
   it from `critic-template.md` in this folder, filling every `<…>` from the target and the wiki: whole-project
   critique, a walk-through on paper, the real thing is the truth and docs a map, may challenge project rules in a separate finding,
   wiki searched freely, `wiki/` only, never edits. If it exists, add a line
   pointing it to the new lens skill. Its evals go in `<target>/.claude/alexandria/evals/<target>-critic/`.
5. **Write `<skill>/evals/`**: 3–5 `.md` files, each a realistic review or decision prompt set in the target, plus the
   points a good answer must contain (with node ids).
6. **Write `<skill>/build.yaml`**: `alexandria_commit` (`git rev-parse HEAD`), `lens`, `wiki_path`, `date`, `nodes`
   (every node id the skill cites).
7. **Target settings**: ensure `<wiki_path>` is in `permissions.additionalDirectories` of
   `<target>/.claude/settings.json` (create the key if absent; change nothing else). Ensure the target's `CLAUDE.md`
   has at most one Alexandria pointer line naming the critic and the lens skills; update that line, don't add another.
8. **Check**: every node id cited in SKILL.md, the critic and evals exists under `wiki/`; no 8+ word run from
   `raw/` (`tools/check_copy.py` on the written files if it accepts paths, else `rg` spot checks). Report the files
   written. Don't commit in the target unless the user asks; commit the Alexandria side (lens edits) here.
