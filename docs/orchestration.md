# Orchestration: one session per stage

Optional, for long sources. Every message in an interactive session re-sends its whole context, so one session that
drives a whole book can cost more than all the headless jobs together. Instead, one small session orchestrates, and each
stage runs in its own fresh session that ends when the stage does.

- **Orchestrator:** writes the stage brief, starts the session, runs the checks below, starts the next stage. It
  doesn't read wiki nodes or staging files unless a check fails.
- **Stage session:** runs the stage's skill, commits, reports in a few lines. Design questions go back to the
  orchestrator.

Stages that write `wiki/` or `staging/<id>/` run one at a time. Parallelism stays inside `run_agents.py`.

| # | Stage | Steps | Done when |
|---|---|---|---|
| 1 | Seed + read | study 1–2 | `check_staging.py <id>` clean |
| 2 | Merge | study 3–5 (strongest model) | `check_wiki.py` exit 0, committed |
| 3 | Audit + gaps | exam audit 1–2 | `exam_score.py <id>` printed, committed |
| 4 | Re-read r1 | exam audit 3, up to the merge report | `check_staging.py <id> --round r1` clean |
| 5 | Merge r1 | exam audit 3: decide, apply, lint (strongest model) | `check_wiki.py` exit 0, committed |
| 6 | Re-audit | exam audit 4–6 | scores in `wiki/log.md`, `check_copy.py` exit 0, committed |

Repeat 4–6 as r2 only for chunks still below 80%.

## Brief template

```
Stage <n> (<name>) for source <id>, round <rN>. Working dir <path>.
Run the <study|exam> skill, steps <…>, with the project's virtual environment active.
- Work on <id> only. Don't study another source or run apply.
- Never commit raw/ or staging/.
- Don't change tools, briefs or design; if something needs it, stop and report.
Done when: <from the table>. Report in 5 lines or fewer: commit, counts or scores, problems.
```

## Checks between stages

- `git log -1 --stat`: the commit touches only expected paths.
- `git status --short`: clean.
- The stage's own check, rerun, by exit code.

If a check fails, send the output back to the same session; it has the context.
