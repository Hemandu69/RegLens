# Evaluation data

- `testset.dev.jsonl` (60%): tune retrieval, prompts and the abstention threshold on this only.
- `testset.heldout.jsonl` (40%): run once per milestone. Never tune on it. **Write these
  questions yourself**, without looking at what the system returns.

The current dev file holds 22 seed questions on the KYC Master Direction (`"author":
"seed-claude"`), with supporting paragraphs checked against the stored text. Review them,
then grow the set to 150-200 across all four MVP topics (plan D1).

One JSON object per line:

```json
{"id": "kyc-001", "question": "...", "business_type": "bank", "as_of": null,
 "answerable": true,
 "supporting": [{"doc": "RBI/DBR/2015-16/18", "para_no": "46(b)"}],
 "key_points": ["..."], "question_type": "simple_lookup", "author": "you"}
```

- `supporting.doc`: the document's reference number (or its official URL). Paragraphs are
  named by their official number, not database IDs, so the set survives re-parsing.
- `as_of`: `null` means today; set a date for date-sensitive questions.
- `question_type`: `simple_lookup`, `multi_paragraph`, `date_sensitive`, `amended`,
  `not_covered`, `exact_term`.

Run: `uv run python -m reglens_eval.retrieval_eval --split dev`. Results are also saved in the
`eval_runs` table with the git SHA and model versions.

Scoring: a retrieved sub-clause of a supporting paragraph counts (asking about "paragraph 17's
conditions" is answered by 17(i)-(viii)); a parent never does. Strict exact-match scores are
reported next to it.
