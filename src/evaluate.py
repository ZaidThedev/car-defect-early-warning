"""Eval harness: score the baseline or an LLM run with the same metrics.

Day-to-day (tune set only):
    python src/evaluate.py --model baseline
    python src/evaluate.py --model llm --run-id 20261126T120000-tune-v1

Final result (golden set, once per model, at the end):
    python src/evaluate.py --model baseline --final
    python src/evaluate.py --model llm --final                        # Haiku, chosen prompt
    python src/evaluate.py --model llm --final --llm-model claude-sonnet-5-5

Same-subset comparison (golden, no new API calls): score the baseline and earlier golden
LLM runs only on the complaints one run answered, so an incomplete run can be compared
fairly. Calls that failed in the other runs still count as "no class predicted".
    python src/evaluate.py --compare-on SONNET_RUN_ID --runs HAIKU_RUN_ID SONNET_RUN_ID

This is the only file allowed to load the golden set (a test checks it). --final
writes eval/results/final_<baseline or LLM model id>.json with scores only: no
complaint texts and no list of individual mistakes, so nobody can tune a prompt on
golden errors. It refuses to run twice for the same model unless --again is given,
so the golden set is not used over and over like a tuning set.
"""

import argparse
import json
from datetime import UTC, datetime

from load_data import PROJECT_DIR
from metrics import confusions, score
from splits import CLASSES, load_split, load_tune_set

RESULTS_DIR = PROJECT_DIR / "eval" / "results"


def baseline_predictions(texts):
    from baseline import load_model, predict

    return predict(load_model(), texts)


def run_log_row(run_id):
    """The cost-log row of an LLM run. A clear error if the run id is unknown."""
    import csv

    from classify_llm import RUN_LOG

    with RUN_LOG.open(newline="", encoding="utf-8") as f:
        row = next((r for r in csv.DictReader(f) if r["run_id"] == run_id), None)
    if row is None:
        raise SystemExit(f"Run {run_id} is not in {RUN_LOG.name}. Check the run id.")
    return row


def llm_run_predictions(run_id, odinos):
    """Predictions of an earlier LLM run, in the order of odinos, and its cost row."""
    from classify_llm import PREDICTIONS_DIR

    log = run_log_row(run_id)
    rows = {}
    for line in (PREDICTIONS_DIR / f"llm_{run_id}.jsonl").read_text().splitlines():
        r = json.loads(line)
        rows[r["odino"]] = r["predicted"] or []
    missing = [o for o in odinos if o not in rows]
    if missing:
        print(f"note: {len(missing)} complaints were not in this run and are skipped")
    return [rows.get(o) for o in odinos], log


def llm_run_results(run_id):
    """Per-complaint results of an earlier LLM run, and its cost-log row."""
    from classify_llm import PREDICTIONS_DIR

    row = run_log_row(run_id)
    lines = (PREDICTIONS_DIR / f"llm_{run_id}.jsonl").read_text().splitlines()
    results = {r["odino"]: r for r in map(json.loads, lines)}
    return results, row


def compare_on_subset(subset_run, runs):
    """Score baseline and LLM golden runs on the complaints subset_run answered."""
    answered_by, subset_row = llm_run_results(subset_run)
    if subset_row["split"] != "golden":
        raise SystemExit("--compare-on needs a golden run")
    odinos, texts, y_true = load_split("golden", allow_golden=True)
    keep = [i for i, o in enumerate(odinos) if answered_by[o]["error"] is None]
    y_sub = [y_true[i] for i in keep]
    print(f"subset: {len(keep)} of {len(odinos)} golden complaints answered by {subset_run}")

    entries = {"baseline": baseline_predictions([texts[i] for i in keep])}
    failed = {"baseline": 0}
    for run_id in runs:
        results, row = llm_run_results(run_id)
        name = f"{row['model']} ({row['prompt_version']})"
        entries[name] = [results[odinos[i]]["predicted"] or [] for i in keep]
        failed[name] = sum(results[odinos[i]]["error"] is not None for i in keep)

    out = {"subset_run": subset_run, "complaints": len(keep), "models": {}}
    for name, y_pred in entries.items():
        result = score(y_sub, y_pred, CLASSES)
        result["failed_calls_in_subset"] = failed[name]
        out["models"][name] = result
        print(
            f"{name:35} macro-F1 {result['macro_f1']:.3f}  micro-F1 {result['micro_f1']:.3f}  "
            f"exact {result['exact_match']:.3f}  failed {failed[name]}"
        )
    out["scored_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    path = RESULTS_DIR / f"compare_on_{subset_run}.json"
    path.write_text(json.dumps(out, indent=2) + "\n", newline="\n")
    print(f"saved {path.relative_to(PROJECT_DIR)}")


def report(result, y_true, y_pred, cost_row=None):
    print(f"complaints: {result['complaints']}")
    print(f"macro-F1: {result['macro_f1']:.3f}  micro-F1: {result['micro_f1']:.3f}  ", end="")
    print(f"exact match: {result['exact_match']:.3f}")
    print(f"{'class':30} {'n':>5} {'prec':>6} {'rec':>6} {'F1':>6}")
    for name, c in sorted(result["per_class"].items(), key=lambda kv: -kv[1]["support"]):
        p, r, f1 = c["precision"], c["recall"], c["f1"]
        print(f"{name:30} {c['support']:>5} {p:>6.3f} {r:>6.3f} {f1:>6.3f}")
    print("most common misses (true -> predicted instead):")
    for (missed, instead), n in confusions(y_true, y_pred, top=10):
        print(f"  {missed} -> {instead}: {n}")
    if cost_row:
        per_1k = 1000 * float(cost_row["cost_usd"]) / int(cost_row["complaints_sent"])
        print(
            f"cost: ${float(cost_row['cost_usd']):.4f}, ${per_1k:.3f} per 1,000 complaints, ",
            end="",
        )
        print(f"{cost_row['failed_calls']} failed calls")


def main():
    parser = argparse.ArgumentParser(description="Score the baseline or an LLM run.")
    parser.add_argument("--model", choices=["baseline", "llm"])
    parser.add_argument(
        "--compare-on", metavar="RUN_ID", help="golden run whose answered complaints set the subset"
    )
    parser.add_argument("--runs", nargs="*", default=[], help="golden LLM runs to compare")
    parser.add_argument("--run-id", help="LLM run to score (tune set)")
    parser.add_argument("--final", action="store_true", help="score on the golden set")
    parser.add_argument("--prompt", help="LLM prompt version for --final (default: chosen one)")
    parser.add_argument("--llm-model", default="claude-haiku-5-5", help="LLM model id for --final")
    parser.add_argument("--again", action="store_true", help="allow a second --final run")
    parser.add_argument(
        "--resume",
        metavar="RUN_ID",
        help="finish a golden LLM run: re-send only its failed calls (same model and prompt)",
    )
    args = parser.parse_args()

    if args.compare_on:
        compare_on_subset(args.compare_on, args.runs)
        return
    if not args.model:
        parser.error("--model is required")

    cost_row = None
    if not args.final:
        odinos, texts, y_true = load_tune_set()
        if args.model == "baseline":
            y_pred = baseline_predictions(texts)
        else:
            if not args.run_id:
                parser.error("--run-id is needed to score an LLM run")
            y_pred, cost_row = llm_run_predictions(args.run_id, odinos)
            kept = [i for i, p in enumerate(y_pred) if p is not None]
            y_true, y_pred = [y_true[i] for i in kept], [y_pred[i] for i in kept]
        report(score(y_true, y_pred, CLASSES), y_true, y_pred, cost_row)
        return

    name = "baseline" if args.model == "baseline" else args.llm_model
    out = RESULTS_DIR / f"final_{name}.json"
    if out.exists() and not (args.again or args.resume):
        raise SystemExit(f"{out.name} exists. The golden set is scored once; use --again.")
    odinos, texts, y_true = load_split("golden", allow_golden=True)
    if args.model == "baseline":
        from baseline import MODEL_FILE, file_fingerprint

        y_pred = baseline_predictions(texts)
        about = {"model": "baseline", "model_sha256_16": file_fingerprint(MODEL_FILE)}
    else:
        from classify_llm import PROMPT_VERSION, classify_texts

        if args.resume:
            # Same run, finished: only calls that failed (network, no credit) are sent again.
            previous, first_row = llm_run_results(args.resume)
            model, prompt = first_row["model"], first_row["prompt_version"]
            if first_row["split"] != "golden" or model != args.llm_model:
                raise SystemExit("--resume needs a golden run of the same --llm-model")
            todo = [i for i, o in enumerate(odinos) if previous[o]["error"]]
            rows = [first_row]
            if todo:
                _, retried, row = classify_texts(
                    [odinos[i] for i in todo],
                    [texts[i] for i in todo],
                    split="golden",
                    model=model,
                    prompt_version=prompt,
                )
                rows.append(row)
                previous.update(
                    {r.odino: {"predicted": r.predicted, "error": r.error} for r in retried}
                )
            results = [previous[o] for o in odinos]
        else:
            model, prompt = args.llm_model, args.prompt or PROMPT_VERSION
            _, results, row = classify_texts(
                odinos, texts, split="golden", labels=y_true, model=model, prompt_version=prompt
            )
            results = [{"predicted": r.predicted, "error": r.error} for r in results]
            rows = [row]
        # A failed call counts as "no class predicted", so failures lower the score.
        y_pred = [r["predicted"] or [] for r in results]
        failed = sum(r["error"] is not None for r in results)
        cost_row = {
            "cost_usd": round(sum(float(r["cost_usd"]) for r in rows), 6),
            "complaints_sent": len(odinos),
            "failed_calls": failed,
            "run_ids": [r["run_id"] for r in rows],
        }
        about = {"model": model, "prompt_version": prompt, "failed_calls": failed}
    result = {**about, **score(y_true, y_pred, CLASSES)}
    report(result, y_true, y_pred, cost_row)
    result["confusions"] = [[m, i, n] for (m, i), n in confusions(y_true, y_pred, top=15)]
    result["scored_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    result["cost"] = cost_row
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n", newline="\n")
    print(f"saved {out.relative_to(PROJECT_DIR)}")


if __name__ == "__main__":
    main()
