# Evaluation data

- `testset.dev.jsonl` (60%): tune retrieval, prompts and the abstention threshold on this
  only. The CI quality gate (`eval/quality_gates.yaml`) runs on it.
- `testset.heldout.jsonl` (40%): **run once per milestone, never tune on it.** Nothing in
  the code, prompts or thresholds may change because of a held-out result.

## Who wrote what

Every question has an `author`. Report results by author, because they aren't equally strong
evidence:

- `seed-claude` (dev): written by Claude while building the system.
- `claude` (held-out `ho-c*`): written by Claude from the paragraph text only, avoiding every
  paragraph the dev set uses, and never run through search or answering before the scored
  run. Claude had seen many RegLens answers by then, so treat these as weaker evidence.
- `you` (held-out `ho-h*`): written by the project owner without trying them on RegLens.
  The strongest evidence. None yet: the owner chose to have Claude write all 24 for now
  (30 Nov 2026). Add `ho-h*` questions any time; they're reported separately.

## Writing your held-out questions

1. Read the KYC Master Direction, not RegLens: open the official page, or dump the stored
   paragraphs with `uv run reglens-ingest parse-report 11 --out data/kyc.md`.
2. **Don't ask RegLens any of them** (not on the site, not with `/search`). A question you
   have tried is no longer held out.
3. Avoid paragraphs already used by `testset.dev.jsonl` or the `ho-c*` questions.
4. Mix the types, roughly: 5 `simple_lookup`, 2 `multi_paragraph`, 1-2 `date_sensitive`
   (set `as_of`), 1 `amended`, 1 `exact_term`, 2 `not_covered` (topics outside the KYC
   direction, e.g. digital lending or payment aggregator rules).
5. Add one line per question to `testset.heldout.jsonl`, with ids `ho-h01`, `ho-h02`, ...
   and `"author": "you"`.

One JSON object per line:

```json
{"id": "ho-h01", "question": "...", "business_type": "bank", "as_of": null,
 "answerable": true,
 "supporting": [{"doc": "RBI/DBR/2015-16/18", "para_no": "46(b)"}],
 "key_points": ["..."], "question_type": "simple_lookup", "author": "you"}
```

- `supporting.doc`: the document's reference number (or its official URL). Paragraphs are
  named by their official number, not database IDs, so the set survives re-parsing.
- `as_of`: `null` means today; set a date for date-sensitive questions.
- `business_type`: `bank`, `digital_lender`, `payment_aggregator`, `ppi_issuer` or `null`.
- `question_type`: `simple_lookup`, `multi_paragraph`, `date_sensitive`, `amended`,
  `not_covered`, `exact_term`.
- Not covered: `"answerable": false, "supporting": [], "key_points": []`.

Check the file without running RegLens on it (it only looks the paragraphs up):
`uv run python -m reglens_eval.heldout --check`.

## Running

- Dev: `uv run python -m reglens_eval.retrieval_eval --split dev` and
  `uv run python -m reglens_eval.answer_eval --split dev`.
- Held-out, once per milestone: `uv run python -m reglens_eval.heldout`. It scores retrieval
  and answers, splits the results by author, saves the run in `eval_runs` with the git SHA,
  and refuses to run again for the same commit.

Scoring: a retrieved sub-clause of a supporting paragraph counts (asking about "paragraph 17's
conditions" is answered by 17(i)-(viii)); a parent never does. Strict exact-match scores are
reported next to it. Confidence intervals are 95% bootstrap intervals over questions.
