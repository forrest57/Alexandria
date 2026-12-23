# Alexandria — design

## 1. What it is

Alexandria turns sources into project-specific Claude Code artifacts:

- **Sources:** books and papers (PDF), web pages, talk and podcast transcripts.
- **Knowledge base:** agents study the sources into a linked wiki of small, paraphrased, page-referenced notes.
- **Output:** an *apply* step compiles the relevant part of the wiki, through a *lens* (target project + goal), into a
  compact skill, evals, and a critic agent that searches the whole wiki at runtime.

It follows Karpathy's "LLM Wiki" pattern (https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f): immutable
raw sources, a wiki the LLM writes and maintains, a schema file that guides it, and periodic lint. Alexandria adds two
steps:

1. **Exam.** An auditor compares the wiki with the original text. What the wiki missed becomes a targeted re-read.
2. **Apply.** The wiki is compiled into a skill for one project and goal.

Why not something else: docs-to-skill converters have no graph and no project lens. GraphRAG-style tools answer
questions at runtime but build their graph without page evidence or copy control. Here the wiki already is the graph.

Nothing here is tied to a field. The briefs ask for what a *practitioner* would act on: reasons, conditions, failure
cases, thresholds and worked cases. The field enters through the sources, the lens, and the blanks that apply fills in
`critic-template.md`. It suits sources that argue for ways of doing things; reference manuals and fiction fit poorly.

## 2. Hard rules

1. `raw/` is never committed. Source text lives only there.
2. The wiki never contains copied text. Notes are short paraphrases with page or timestamp references.
3. Every edge carries evidence. An edge without evidence is dropped.
4. The schema is fixed and small. Add a type only when an existing one clearly fails, and record why here.
5. Readers *propose* new concepts. Only the merge pass creates them.
6. Apply writes into a target project only when the user asked for that run.

The copy check finds runs of 8 or more shared words. It catches copying, not every legal problem: a detailed paraphrase
of a whole book can still raise copyright questions. Think before publishing a wiki made from other people's books.

## 3. The four stages

| Stage | Input | Output | Done by |
|---|---|---|---|
| **ingest** | a file + a source id | `raw/<id>/`, `wiki/sources/<id>.md` | script (PDF), by hand (text) |
| **study** | `raw/<id>/`, `wiki/registry.yaml` | `staging/<id>/<chunk>.md` → `wiki/` nodes, registry, log | headless reader jobs + merge in the main thread |
| **exam** | `raw/<id>/`, `wiki/` | `exams/<id>/<chunk>/`, re-read tasks | headless auditor jobs |
| **apply** | `lenses/<lens>.md`, the target's docs, `wiki/` | skill, evals and critic agent in the target | main thread |

Sources are processed one after another. Within a source, chunks (chapters, sections) are read in parallel.

### 3.1 Ingest

- **PDF** (`tools/ingest_pdf.py`, PyMuPDF; `ocrmypdf` only when there is no text layer):
  - Text goes to one file per page, `raw/<id>/pages/0001.txt`. The first line is `[pdf N | p. X]`: the PDF index and the
    printed page, so a search hit is already a citation. Printed numbers come from the PDF's page labels, else from
    page-number lines in the text.
  - Notes cite the printed page (`p.X`). Sources without printed numbers cite `pdf N`.
  - `raw/<id>/chunks.yaml` labels every page range `front | body | notes | bibliography | index | other`. Only `body`
    goes to readers. Endnotes are attached to the chapter they belong to.
  - The index is parsed into `index_seeds.yaml` (suggested concepts), the bibliography into `cited.yaml`.
  - `chunks.yaml` is the editable truth: rerunning keeps hand fixes, `--resplit` regenerates it, `--headings` splits on
    chapter headings when the outline is unusable. A paper is one body chunk.
- **Web page or transcript** (by hand): the text is `raw/<id>/page.md`, and chunks use `lines: [a, b]`. `cite:` in
  `chunks.yaml` picks the reference style: `line` (`§l.N`), `timestamp` (`@mm:ss`), or by heading (`§Heading`) when it
  is absent.
- **Images** (by hand): a source node with `kind: image-set`, evidence `§<file name>`. The copy check skips these.

### 3.2 Study

1. For a source with an index, seed the registry with concept-like index terms (`seed: true`). Seeds no reader uses are
   removed at the merge.
2. One reader job per body chunk. It gets the brief, the registry and its pages, and writes only its own staging file.
3. `check_staging.py` reports broken blocks, bad edges, missing page refs and copied runs before anything is merged.
4. The merge (`merge_staging.py`) does the mechanical part: combining blocks, resolving aliases, dropping bad edges,
   writing nodes, registry and log. The judgment stays with the main thread, one line per proposed concept in
   `staging/<id>/decisions.yaml`:
   - `accept`: a new concept;
   - `merge <id>`: an existing concept under another name; the new name becomes an alias;
   - `refine <id>`: a narrower version of an existing concept, plus a `refines` edge.
   `wiki_search.py --similar` lists near-duplicates by embedding similarity. These are hints, never automatic merges.
5. `check_wiki.py` must pass.

### 3.3 Exam

The default is a **packed audit**, one job per chunk:

1. A script packs the chunk's pages and every wiki node that cites them into one prompt. A job with no tools lists every
   point on the pages a practitioner would act on, and marks it `covered | partial | missing | wrong`.
2. `audit_gaps.py` turns the rest into gap lines with the two nearest nodes as hints, because the point may live in a
   node that cites other pages. It also adds `link` gaps where a covering node has no edge to its concept, so the note
   can't be found from there.
3. Gaps go back to a focused re-read, then a merge, then the chunk is audited again. A chunk scores covered = 1,
   partial = 0.5. One re-read round is the default; a second only below 80%.

The **chapter exam** is a sample check on one or two PDF chunks. An examiner writes questions and a key from the pages,
an answerer answers using only the wiki, and a fresh grader compares. It also tests whether a note can be *found*, which
the audit can't see. In a trial on six chapters it cost 3.6 times as much as the audit.

**What the score means.** It measures how much of the source the wiki carries. It does not show that the wiki improves
decisions; §5 is the test for that.

### 3.4 Apply

1. Read the lens and the target's `CLAUDE.md` and docs; list the constraints.
2. Select nodes: start at the lens's seed concepts, follow edges 1–2 hops, search for more.
3. Write into the target, per lens: `.claude/skills/<lens-id>/SKILL.md` (under ~250 lines; rules, defaults with ranges,
   when-not-to, each citing node ids), `evals/`, and `build.yaml` (wiki commit, lens, cited nodes, date).
4. Once per target: `.claude/agents/<target>-critic.md`, from
   `.claude/skills/apply/critic-template.md`. A compiled skill keeps a few hundred lines out of a large wiki and drops
   what a review needs most: exact ranges, examples and disagreements between sources. So the critic searches the wiki
   freely at runtime. It treats the real thing as the truth and docs as a map, and drops any finding that lacks either a
   verified target fact or a wiki node.
5. Add the wiki path to the target's `permissions.additionalDirectories`, and at most one pointer line to its
   `CLAUDE.md`.

An earlier version generated one reviewer per lens that started from the code and a checklist. Its findings were ones a
generic review could have given, so a single whole-project critic replaced it.

## 4. Running it

### 4.1 Agent jobs (`tools/run_agents.py`)

Readers, re-readers, auditors, examiners, answerers and graders are headless `claude -p` jobs, without MCP servers.

Read, re-read and audit are **packed**: brief, registry, pages and nodes go in on stdin, and the job answers in one turn
with no tools. An agentic job re-reads its whole context on every tool call; on one long book that cost about 270k tokens
per chapter, against 65k packed. Answerers stay agentic, because finding notes is what they test.

Jobs whose output exists are skipped, so rerunning the same command resumes after a usage limit. Logs go to
`staging/_runs/`. `tools/usage_report.py` adds up the tokens.

### 4.2 Pipeline (`tools/pipeline.py`)

`pipeline.py study <id>` runs seed check → read → staging check → merge report → merge → lint, from the first step not
done on disk. It stops (exit 2, reason in `staging/<id>/STATUS.md`) only where judgment is needed: seeding, staging
problems, merge decisions and lint errors.

For long sources, running each stage in its own session keeps the driving context small: docs/orchestration.md.

### 4.3 Search (`tools/wiki_search.py`)

BM25 plus `bge-small-en-v1.5` embeddings on the CPU, merged by reciprocal rank fusion, with each hit's edges listed. The
index is in `.cache/` and re-embeds only changed nodes. The first run downloads the model. Results are pointers: open
the node before using it.

### 4.4 Lint (`tools/check_wiki.py`)

Fails on missing frontmatter, an id that doesn't match its file name, an unknown relation, an edge without valid
evidence or with a missing target, a concept missing from the registry, a duplicate alias, and any run of 8+ words
shared with the source text. Warns on orphans, concepts nothing supports, and parameters without a range.

The copy check needs the source's text in `raw/`. Without it (a fresh clone), the lint warns that the check was skipped.

### 4.5 Models

Headless jobs use Sonnet (`--model sonnet` in `run_agents.py`). Merge decisions and apply are judgment calls in the main
thread; use the strongest model you have.

## 5. Does the wiki help? (`tools/decision_test.py`)

Real open decisions from the target project are each answered twice, once with the wiki and once without, under the same
brief and length limit, and without naming any source. You pick the better answer blind, and the script counts how often
the wiki won. This is the only check of whether a wiki adds anything beyond what the model already knows. Run it before
trusting the exam scores.

`exams/_decisions/<lens-id>/scenarios.yaml` holds `context` (what the project is) and `scenarios` (a list of decisions).

## 6. Schemas

### Node

The file name is the node id: lowercase kebab-case, unique across the wiki. The folder matches the type.

```markdown
---
id: warning-fatigue
type: concept            # concept | claim | parameter | example | source
title: Warning fatigue
aliases: [alarm fatigue]                 # concepts only; mirrors registry.yaml
sources: [doe-clear-writing-2020]
---
Each extra warning makes people less likely to heed the next one (p. 12). Links inline like [[attention]].

## Edges
- depends-on [[attention]] — doe-clear-writing-2020 p.12
```

| Type | Meaning | Extra fields |
|---|---|---|
| `concept` | a named idea | `aliases` |
| `claim` | one assertion a source makes | `stance_of` (whose claim) |
| `parameter` | a tunable number | `value`, `unit`, `range`, `context` |
| `example` | a concrete case | `media`, `ref` |
| `source` | a book, page or talk | `kind`, `author`, `year`, `license`, `raw_path`, `original_filename`, `chunks` |

### Edge

`- <rel> [[<target-id>]] — <evidence>`, in the `## Edges` section of the node it leaves from. Evidence is
`<source-id>` plus `p.N`, `p.N–M`, `pdf N`, `@mm:ss`, `§heading` or `frames a–b`.

| Rel | Typical use |
|---|---|
| `supports` | claim → concept or claim |
| `contradicts` | claim ↔ claim (record on both sides) |
| `refines` | narrower → broader |
| `example-of` | example → concept or claim |
| `depends-on` | concept → concept that must hold first |
| `measured-in` | parameter → where the number came from |

Edges live in the body, not the frontmatter, so Obsidian's graph and backlinks show them.

### Registry

`wiki/registry.yaml` holds only concepts: id, aliases and a one-line summary. It is the dedup key and the readers'
vocabulary. Aliases are unique across the whole registry.

## 7. Not built

- Scripts for web pages, plain text and transcripts. The rest of the pipeline accepts them once `page.md` and
  `chunks.yaml` exist (§3.1).
- Measuring video clips into `parameter` nodes. `frames a–b` is accepted as evidence for notes made by hand.
- A pipeline runner for the exam; its steps are run one by one (`.claude/skills/exam/SKILL.md`).
- The chapter exam for text sources. They rely on the audit.
