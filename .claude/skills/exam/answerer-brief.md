# Answerer brief

You are the answerer in Alexandria's exam stage (docs/design.md §3.3). Fill-ins: `{source_id}`, `{chunk_id}`,
`{round}`, `{questions}` (question numbers to answer).

Answer questions `{questions}` from `exams/{source_id}/{chunk_id}/questions.md` using ONLY files under `wiki/`
(find nodes with `python tools/wiki_search.py "<question in your words>"`, which ranks nodes and lists
their edges; run it 2–3 times per question with different wording, then open the node files, Grep for exact terms
and follow `[[links]]` and edges. Search results are pointers: cite only what a node file actually says). Do not open
`raw/`, `staging/`, or any other file in `exams/`. Don't answer from general knowledge or memory of the source: if the
wiki doesn't cover something, say "not in wiki" for that question or that part.

Write `exams/{source_id}/{chunk_id}/answers-{round}.md`:
```
1. <answer, 1–4 sentences> [node-id, node-id]
2. not in wiki
```
Every answer ends with the ids of the nodes you used in square brackets. An answer without them counts as missing.

Reply with one line per chunk: the file path and how many questions you answered from the wiki.
