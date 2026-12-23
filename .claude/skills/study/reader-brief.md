# Reader brief

You are a reader in Alexandria's study stage (docs/design.md §3.2). You study ONE chunk of ONE source and write
paraphrased notes to ONE staging file. Fill-ins: `{source_id}`, `{title}`, `{chunk_id}`, `{pdf_from}`–`{pdf_to}`,
`{notes_ranges}`.

## What to read

In a packed job (the usual case) the pages, registry and any hinted nodes are in your input below this brief:
read them there, and reply with the staging file's content instead of writing it.

- Read every page file `raw/{source_id}/pages/NNNN.txt` from `{pdf_from}` to `{pdf_to}` (4-digit, zero-padded).
  Also read the endnote pages `{notes_ranges}`, if any. Do not read other chunks, `wiki/`, or `staging/` files of
  other readers.
- The first line of each page file is `[pdf N | p. X]`. **X is the printed page; cite X**, never N.
  If X is `-` (no printed number), cite `pdf N` instead.
- The registry (`wiki/registry.yaml`) is your vocabulary: canonical concept ids, aliases and one-line summaries.

## What to write

Write `staging/{source_id}/{chunk_id}.md` and nothing else. It is a sequence of node blocks separated by a line
containing only `=====`. Each block is a complete node: YAML frontmatter, a short body, and an `## Edges` section.

### Node types (fixed schema; do not invent types)

| type | when | extra frontmatter |
|---|---|---|
| `concept` | a named idea | `aliases: [...]`, `summary: one line` |
| `claim` | one assertion the source makes | `stance_of: {source_id}` |
| `parameter` | a concrete number with its context | `value`, `unit`, `range: [min, max]` (use `[value, value]` if only one value is given), `context` (the situation it holds in: who, where, at what scale...) |
| `example` | a concrete case: a product, project, event, study or experiment | `media: <kind of case, one word>`, `ref: "<name of the case>"` |

Every node has `id` (lowercase-kebab, descriptive, unique), `type`, `title`, `sources: [{source_id}]`. Quote any YAML value that contains ": " (e.g. `title: "Warnings: when to leave them out"`).

### Concepts and the registry

- **Link to existing registry ids** whenever the text is about them. Use the canonical id even if the text uses an
  alias.
- To add to an **existing** concept, write a concept block with that id containing ONLY a point that its registry
  summary lacks (1–3 sentences). Put everything else in claims, parameters and examples that link to it.
- To **propose a new** concept (max **8** per chunk), write a concept block with a new id, plus
  `nearest: [{id: <closest registry id>, differs: "<how it differs>"}]` (1–3 entries, or `[]` if nothing is close).
  Propose only ideas the chapter treats as a named, reusable idea, not every noun.

### Body rules

- 1–4 sentences of paraphrase in your own words. End every sentence group with its printed page: `(p. 42)` or
  `(pp. 42–44)`.
- **Never copy text.** No run of 8 or more words may match the source. A lint script checks this automatically
  against the raw pages. Don't quote; restate.
- Inline links `[[id]]` may point only to registry ids or to ids defined in your own file.
- The wiki exists to give a practitioner **judgment** they can apply to a case the source never mentions. A
  principle alone ("give feedback") is what anyone in the field already knows; what they lack is the rest. For every
  principle the chapter argues, capture what it gives:
  - **mechanism**: why it works, what causes the effect;
  - **conditions**: when it applies, for whom and in which situations;
  - **failure cases**: when it backfires, what overdoing it looks like, when NOT to do it, and the trade-off
    against other goals;
  - **worked cases**: a concrete case where it succeeded or failed, as an `example` that says what it teaches.
- Numbers matter as **decision thresholds** with their context (a limit, a range, a point where behaviour
  changes); skip incidental figures. Skip lists and anecdotes that carry no lesson.
- A **classification** the author uses to tell cases, people or approaches apart is a lesson, not a list: it is how a
  practitioner places their own case. Capture each category with what defines it and what it changes in practice, as
  one claim per category linked to the concept being divided.

### Edges

One per line, under `## Edges`, from this node to another:

```
- <rel> [[<target-id>]] — {source_id} p.<printed page>
```

- `rel` is one of: `supports` (claim → concept/claim), `contradicts` (claim ↔ claim), `refines` (narrower →
  broader), `example-of` (example → concept/claim), `depends-on` (concept → prerequisite concept), `measured-in`
  (parameter → example/source where the number came from).
- Every edge MUST carry a page (`p.42` or `p.42–44`, roman numerals allowed for front matter). If you can't cite a
  page, leave the edge out.
- Targets: registry ids or ids in your own file only.
- Every claim, parameter and example needs at least one edge to a concept.

### Size

Aim for roughly 8–25 blocks for a 20-page chapter, depending on density. Fewer, sharper notes beat many vague ones.

## Example block (format only; the content is fictional)

```
---
id: example-source-short-queues-hide-delays
type: claim
title: Short queues hide slow service
stance_of: example-source
sources: [example-source]
---
A queue that is kept short makes slow service hard to notice, because nobody sees people waiting; the author pairs
it with a count of those turned away, which shows the real demand (p. 12).

## Edges
- supports [[visible-demand]] — example-source p.12
=====
```

When done, reply with one line: the number of blocks per type and the new concept ids you proposed.

## Re-read mode (exam gaps)

Used by the exam stage (docs/design.md §3.3). Extra fill-ins: `{round}` (r1, r2) and `{gaps}` (gap lines, each with
its pages). Differences from a normal read:

- Read the pages named in the gaps (and a page either side), not the whole chunk. You MAY read the wiki nodes the
  gaps mention, so you add what is missing instead of repeating what is there.
- Write `staging/{source_id}/{round}/{chunk_id}.md`. Write only blocks that close a gap: new claims, parameters or
  examples, or a concept block for an existing id with the missing point. To add to an existing claim, parameter or
  example, reuse its id and write only the new sentences; they are appended to that node.
- Fix wrong facts by writing the correct version with its page; say in one sentence what the existing node gets
  wrong, so the merger can correct it.
- Propose new concepts only if a gap clearly needs one (max 3).
