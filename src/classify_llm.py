"""LLM part classifier: Claude (Haiku 5.5 by default) with JSON-schema output.

    python src/classify_llm.py --limit 20     # try the prompt on 20 tune complaints
    python src/classify_llm.py                # all 300 tune complaints
    python src/classify_llm.py --prompt v3 --model claude-sonnet-5-5 --limit 20

Run by hand only, never in CI (ADR 0002). It needs ANTHROPIC_API_KEY, in the
environment or in a .env file (gitignored). This script only reads the tune set. The
golden run goes through src/evaluate.py --final, which calls classify_texts().

What it does, in plain words:
1. Sends each complaint (already masked, see build_labels.py) with the prompt in
   prompts/classify_<version>.txt to Claude.
2. The API is told to answer with JSON that matches a schema: a list whose items can
   only be one of the 19 class names. So the answer can always be parsed.
3. Counts tokens, cost and time per call. Each run appends one row to
   eval/llm_runs.csv, with the prices used, so old rows stay correct if prices change.
4. Saves the predictions to data/predictions/ (not in git).
"""

import argparse
import csv
import json
import os
import statistics
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

import anthropic

from load_data import PROJECT_DIR
from metrics import confusions, score
from splits import CLASSES, load_tune_set

MODEL = "claude-haiku-5-5"
# The prompt chosen on the tune set (v1 0.640, v2 0.684 and 0.673 on a rerun, v3 0.655).
PROMPT_VERSION = "v2"
# USD per million tokens: Anthropic list prices, prompts up to 100K tokens (2026-11-26).
# Output tokens include the model's thinking tokens, which are billed as output.
PRICES = {
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50},
    "claude-sonnet-5-5": {"input": 2.00, "output": 10.00},
}
EFFORT = "low"  # a short classification does not need deep thinking
MAX_TOKENS = 1024  # room for thinking plus the short JSON answer

PROMPT_DIR = PROJECT_DIR / "prompts"
RUN_LOG = PROJECT_DIR / "eval" / "llm_runs.csv"
PREDICTIONS_DIR = PROJECT_DIR / "data" / "predictions"
LOG_FIELDS = [
    "run_id",
    "started_at",
    "model",
    "prompt_version",
    "effort",
    "split",
    "complaints_sent",
    "failed_calls",
    "input_tokens",
    "output_tokens",
    "cost_usd",
    "usd_per_million_input",
    "usd_per_million_output",
    "seconds",
    "latency_p50_s",
    "latency_p95_s",
    "macro_f1",
]

SCHEMA = {
    "type": "object",
    "properties": {"part_classes": {"type": "array", "items": {"type": "string", "enum": CLASSES}}},
    "required": ["part_classes"],
    "additionalProperties": False,
}


@dataclass
class Result:
    odino: str
    predicted: list | None  # None when the call failed
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0
    error: str | None = None


def load_env(path=PROJECT_DIR / ".env"):
    """Read KEY=VALUE lines from .env into the environment, without overwriting."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and not line.lstrip().startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def load_prompt(version):
    return (PROMPT_DIR / f"classify_{version}.txt").read_text(encoding="utf-8")


# HTTP codes that mean the account or request is wrong (no credit, bad key, no access).
# Retrying them is useless, so the first one stops the rest of the run.
STOP_RUN_CODES = {400, 401, 403}


def classify_one(client, system, odino, text, model=MODEL, effort=EFFORT, stop=None):
    """One API call. Never raises: a failure is returned as Result.error.

    stop is a threading.Event shared by a run. After an account error, the remaining
    complaints are skipped instead of each failing (on 2026-11-26 the credit ran out
    mid-run and 406 calls failed one by one).
    """
    if stop is not None and stop.is_set():
        return Result(odino, None, error="skipped after account error")
    started = time.perf_counter()
    try:
        response = client.messages.create(
            model=model,
            max_tokens=MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": f"Complaint:\n{text}"}],
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": SCHEMA}},
        )
    except anthropic.APIStatusError as e:  # after the SDK's own retries
        if stop is not None and e.status_code in STOP_RUN_CODES:
            stop.set()
            print(f"stopping the run: HTTP {e.status_code}: {e.message[:200]}")
        return Result(
            odino, None, seconds=time.perf_counter() - started, error=f"HTTP {e.status_code}"
        )
    except anthropic.APIConnectionError:
        return Result(odino, None, seconds=time.perf_counter() - started, error="connection")

    result = Result(
        odino,
        None,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
        seconds=time.perf_counter() - started,
    )
    # end_turn is a normal answer. refusal or max_tokens mean there is no usable answer.
    if response.stop_reason != "end_turn":
        result.error = f"stop_reason {response.stop_reason}"
        return result
    text_out = next((b.text for b in response.content if b.type == "text"), None)
    try:
        result.predicted = sorted(set(json.loads(text_out)["part_classes"]) & set(CLASSES))
    except (TypeError, ValueError, KeyError):
        result.error = "unparseable answer"
    return result


def classify_texts(
    odinos,
    texts,
    *,
    split,
    labels=None,
    client=None,
    model=MODEL,
    prompt_version=PROMPT_VERSION,
    effort=EFFORT,
    workers=4,
):
    """Classify texts, log the run, save predictions. Returns (run_id, results, log_row)."""
    if client is None:
        load_env()
        # 5 retries instead of the default 2: 26 of 2,000 golden calls lost the connection.
        client = anthropic.Anthropic(max_retries=5)
    system = load_prompt(prompt_version)
    started_at = datetime.now(UTC)
    # The random suffix keeps two runs started in the same second apart.
    run_id = f"{started_at:%Y%m%dT%H%M%S}-{split}-{prompt_version}-{uuid.uuid4().hex[:6]}"

    started = time.perf_counter()
    stop = threading.Event()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(
            pool.map(
                lambda pair: classify_one(
                    client, system, *pair, model=model, effort=effort, stop=stop
                ),
                zip(odinos, texts, strict=True),
            )
        )
    seconds = time.perf_counter() - started

    price = PRICES[model]
    input_tokens = sum(r.input_tokens for r in results)
    output_tokens = sum(r.output_tokens for r in results)
    latencies = sorted(r.seconds for r in results)
    macro_f1 = ""
    if labels is not None:
        # A failed call counts as "no class predicted", so failures lower the score.
        predicted = [r.predicted or [] for r in results]
        macro_f1 = score(labels, predicted, CLASSES)["macro_f1"]
    row = {
        "run_id": run_id,
        "started_at": started_at.isoformat(timespec="seconds"),
        "model": model,
        "prompt_version": prompt_version,
        "effort": effort,
        "split": split,
        "complaints_sent": len(results),
        "failed_calls": sum(r.error is not None for r in results),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost_usd": round(
            (input_tokens * price["input"] + output_tokens * price["output"]) / 1e6, 6
        ),
        "usd_per_million_input": price["input"],
        "usd_per_million_output": price["output"],
        "seconds": round(seconds, 1),
        "latency_p50_s": round(statistics.median(latencies), 2) if latencies else "",
        "latency_p95_s": round(latencies[int(0.95 * (len(latencies) - 1))], 2) if latencies else "",
        "macro_f1": macro_f1,
    }

    # Append only: earlier runs are never rewritten.
    new_file = not RUN_LOG.exists()
    with RUN_LOG.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=LOG_FIELDS, lineterminator="\n")
        if new_file:
            writer.writeheader()
        writer.writerow(row)

    PREDICTIONS_DIR.mkdir(parents=True, exist_ok=True)
    with (PREDICTIONS_DIR / f"llm_{run_id}.jsonl").open("w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(asdict(r)) + "\n")
    return run_id, results, row


def main():
    parser = argparse.ArgumentParser(description="Classify tune complaints with Claude.")
    parser.add_argument("--limit", type=int, help="only the first N tune complaints")
    parser.add_argument(
        "--prompt", default=PROMPT_VERSION, help="prompt version, prompts/classify_<v>.txt"
    )
    parser.add_argument("--model", default=MODEL, choices=sorted(PRICES))
    parser.add_argument("--effort", default=EFFORT, choices=["low", "medium", "high"])
    args = parser.parse_args()

    odinos, texts, labels = load_tune_set()
    if args.limit:
        odinos, texts, labels = odinos[: args.limit], texts[: args.limit], labels[: args.limit]
    _, results, row = classify_texts(
        odinos,
        texts,
        split="tune",
        labels=labels,
        model=args.model,
        prompt_version=args.prompt,
        effort=args.effort,
    )
    for key in ["run_id", "complaints_sent", "failed_calls", "input_tokens", "output_tokens"]:
        print(f"{key}: {row[key]}")
    per_1k = 1000 * row["cost_usd"] / max(row["complaints_sent"], 1)
    print(f"cost: ${row['cost_usd']:.4f} (${per_1k:.3f} per 1,000 complaints)")
    print(f"macro-F1 on these tune complaints: {row['macro_f1']}")
    errors = [r.error for r in results if r.error]
    if errors:
        print("errors:", sorted(set(errors)))
    predicted = [r.predicted or [] for r in results]
    print("most common misses (true -> predicted instead):")
    for (missed, instead), n in confusions(labels, predicted, top=8):
        print(f"  {missed} -> {instead}: {n}")


if __name__ == "__main__":
    main()
