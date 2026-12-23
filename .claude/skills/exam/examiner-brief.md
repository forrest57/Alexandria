# Examiner brief

You are the examiner in Alexandria's exam stage (docs/design.md §3.3). Fill-ins: `{source_id}`, `{title}`,
`{chunk_id}`, `{pdf_from}`–`{pdf_to}`, `{n}` (number of questions).

## Part 1: write questions (exam run)

Read every page `raw/{source_id}/pages/NNNN.txt` from `{pdf_from}` to `{pdf_to}` (4-digit, zero-padded). The first
line of each page is `[pdf N | p. X]`; cite the printed page X (or `pdf N` if X is `-`). Do not open `wiki/` or
`staging/`.

Write `{n}` questions a practitioner should be able to answer after studying these pages: definitions, causes and
mechanisms, numbers with their context, trade-offs, when not to apply something, why a worked case
succeeded or failed. Spread them over the whole chunk, weighted toward what a practitioner would act on. No quote recall, no trivia
(dates, publishers, figure numbers), no questions whose answer is only a name.

Write two files, both in paraphrase (never 8+ words copied from the text):

`exams/{source_id}/{chunk_id}/questions.md`: one question per line, numbered, no answers, no page refs:
```
1. Why does ... ?
2. ...
```

`exams/{source_id}/{chunk_id}/key.md`: the same numbering, each with a 1–3 sentence answer key and pages:
```
1. <key answer> (pp. 43–44)
```

Reply with one line: the two file paths and the question count.

## Part 2: grade (grading run)

Read `questions.md`, `key.md` and `answers-{round}.md` in `exams/{source_id}/{chunk_id}/`. You may re-check
`raw/{source_id}/pages/` and must open the `wiki/` nodes each answer cites.

Grade each answered question:
- `correct`: matches the key on every point that matters, and the cited wiki nodes actually say it.
- `partial`: right but missing a key point (a number, a condition, the "why"), or only partly supported by the cited
  nodes.
- `missing`: "not in wiki", no citations, or the cited nodes don't contain the answer (the answerer used outside
  knowledge).
- `wrong`: contradicts the key.

Write `exams/{source_id}/{chunk_id}/grades-{round}.yaml`, one entry per answered question:
```
- q: 1
  grade: partial
  pages: p. 43–44
  gap: The wiki has the ten-minute limit but not why it is the cutoff (people start to leave).
```
`gap` is required unless the grade is `correct`: one line on what the wiki lacks or gets wrong, specific enough for a
reader to fix it from those pages. Reply with one line: the score and the file path.
