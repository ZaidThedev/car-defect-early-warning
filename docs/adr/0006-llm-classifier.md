# ADR 0006: LLM classifier with Claude Haiku 5.5 (and Sonnet 5.5 for comparison)

Date: 2026-11-26. Status: accepted.

## Context

Day 2 compares a classic baseline with an LLM on the same task: which part is a complaint about?
The LLM may only see 2,300 complaints: the 300 tune complaints for prompt work and the 2,000 golden
complaints for one final score (ADR 0002). It must log the cost of every run.

## Decision

1. **Model: Claude Haiku 5.5** (`claude-haiku-5-5`), chosen by Zaid for cost. List price
   $0.10 per million input tokens and $0.50 per million output tokens (prompts up to 100K
   tokens, 2026-11-26). Claude Sonnet 5.5 ($2 / $10) was added at Zaid's request as a
   comparison on the golden set only, with the same prompt and settings. It runs without the
   server-side refusal fallback, so every answer in the comparison comes from the named
   model. A refusal counts as a failed call.
2. **Official `anthropic` Python SDK.** It retries rate limits and server errors itself.
3. **JSON schema output.** The API must answer `{"part_classes": [...]}`, and each item can
   only be one of the 19 class names. Answers are always parseable, and the model cannot
   invent a class.
4. **Effort `low`, thinking left on.** On Haiku 5.5, effort is the documented way to keep
   thinking short. Thinking tokens are billed as output and are in the cost log.
5. **No sampling parameters** (`temperature` etc.): Haiku 5.5 rejects them. The schema and
   the prompt keep the answer stable.
6. **Prompt in a versioned file:** `prompts/classify_<version>.txt`. A new prompt is a new
   file, so every logged run names the exact prompt it used.
   - v1's class descriptions come from `docs/taxonomy.md`.
   - v2 and v3 were written from mistakes on the tune set only.
   - **v2 was chosen** (tune macro-F1 0.684, 0.673 on a rerun). v1 scored 0.640, v3 0.655
     (`docs/results.md`).
7. **Only masked text is sent** (contact details replaced by `[PHONE]`, `[VIN]`, ...).
8. **Cost log: `eval/llm_runs.csv`, append only, one row per run.**
   - Each row has: start time, model, prompt version, effort, split, complaints sent, failed
     calls, input and output tokens, cost in USD, the prices used, run time, median and p95
     latency, and macro-F1.
   - Prices are stored with each row, so old rows stay correct if prices change.
   - The file has no complaint text, so it is committed.
9. **A failed call counts as "no class predicted"** in the score, so failures cannot hide.
10. **Run by hand only, never in CI.** CI has no API key, and tests use a fake client.
11. **Failures are handled in three ways.**
    - **Network errors:** the SDK retries 5 times instead of its default 2. With 2, 26 of
      2,000 golden calls were lost.
    - **Account errors:** an HTTP 400, 401 or 403 (no credit, bad key) stops the run.
      Retrying them is useless, and on 2026-11-26 the credit ran out mid-run, so 406 Sonnet
      calls failed one by one.
    - **Incomplete golden runs:** `src/evaluate.py --resume` finishes them by re-sending only
      the failed calls, with the same model and prompt. This is not tuning, because nothing
      is changed between the two parts.

## Rejected

- **Raw HTTP calls:** the official SDK already handles retries, errors and types.
- **Message Batches (50% cheaper):** at Haiku prices the full 2,300 cost about a dollar, so
  the extra polling code is not worth it.
- **Prompt caching (a mistake, now a follow-up):** I first assumed the prompt was too short
  to cache. The runs show about 1,300 input tokens per call, and most of that is the same
  prompt every time. Haiku 5.5 and Sonnet 5.5 can cache a prompt from 512 tokens. Caching
  would cut most of the input cost, which is most of Sonnet's bill. Not measured yet.
- **Showing the LLM golden mistakes to improve the prompt:** forbidden by the golden-set rule
  (ADR 0002). Prompt versions are compared on tune only.

## Limitations

- The LLM is compared with NHTSA's field, which the baseline learned from 354,051 examples
  and the LLM never saw. Lower agreement is not the same as being wrong.
- 300 tune complaints give noisy per-class scores: some classes have fewer than 10 examples.
- **The Sonnet golden run is partial:** the credit ran out after 1,594 complaints and could not be
  topped up. Sonnet is compared on those 1,594 only (`--compare-on`). They are the oldest
  complaints by ODINO, not a random sample (`docs/results.md`).
- **Haiku's golden run lost 26 calls to network errors.** They count against Haiku.
