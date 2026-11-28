"""LLM classifier tests with a fake client: no network, no API key, no cost."""

import csv
import json
from types import SimpleNamespace

import pytest

import classify_llm


class FakeClient:
    """Answers like the Messages API. Each answer is (stop_reason, text)."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        stop_reason, text = self.answers.pop(0)
        return SimpleNamespace(
            stop_reason=stop_reason,
            content=[
                SimpleNamespace(type="thinking", thinking=""),
                SimpleNamespace(type="text", text=text),
            ],
            usage=SimpleNamespace(input_tokens=1000, output_tokens=200),
        )


@pytest.fixture
def tmp_outputs(tmp_path, monkeypatch):
    monkeypatch.setattr(classify_llm, "RUN_LOG", tmp_path / "llm_runs.csv")
    monkeypatch.setattr(classify_llm, "PREDICTIONS_DIR", tmp_path / "predictions")
    return tmp_path


def run(answers, labels=None):
    client = FakeClient(answers)
    n = len(answers)
    out = classify_llm.classify_texts(
        [str(i) for i in range(n)],
        ["text"] * n,
        split="tune",
        labels=labels,
        client=client,
        workers=1,
    )
    return client, *out


def test_parses_answers_and_counts_failures(tmp_outputs):
    client, run_id, results, row = run(
        [
            ("end_turn", json.dumps({"part_classes": ["engine", "brakes"]})),
            ("refusal", ""),
            ("end_turn", "not json"),
        ],
        labels=[["brakes", "engine"], ["seats"], ["seats"]],
    )
    assert results[0].predicted == ["brakes", "engine"]
    assert [r.error for r in results[1:]] == ["stop_reason refusal", "unparseable answer"]
    assert row["failed_calls"] == 2
    # 3 calls x (1000 input x $0.10 + 200 output x $0.50) per million tokens
    assert row["cost_usd"] == pytest.approx(3 * (1000 * 0.10 + 200 * 0.50) / 1e6)
    assert row["usd_per_million_input"] == 0.10
    # The request asks for JSON limited to the 19 classes and sends no sampling parameters.
    request = client.calls[0]
    assert request["output_config"]["format"]["schema"] == classify_llm.SCHEMA
    assert "temperature" not in request
    assert (tmp_outputs / "predictions" / f"llm_{run_id}.jsonl").exists()


def test_run_log_is_append_only(tmp_outputs):
    run([("end_turn", '{"part_classes": ["seats"]}')])
    run([("end_turn", '{"part_classes": ["seats"]}')])
    with (tmp_outputs / "llm_runs.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2
    assert list(rows[0]) == classify_llm.LOG_FIELDS


def test_schema_only_allows_the_19_classes():
    items = classify_llm.SCHEMA["properties"]["part_classes"]["items"]
    assert len(items["enum"]) == 19


def test_account_error_stops_the_run(tmp_outputs):
    """No credit (HTTP 400) on the 2nd call: the rest are skipped, not sent one by one."""
    import anthropic
    import httpx2

    class NoCreditClient(FakeClient):
        def create(self, **kwargs):
            if len(self.calls) == 1:
                self.calls.append(kwargs)
                request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
                raise anthropic.BadRequestError(
                    "credit balance is too low",
                    response=httpx2.Response(400, request=request),
                    body=None,
                )
            return super().create(**kwargs)

    client = NoCreditClient([("end_turn", '{"part_classes": ["seats"]}')] * 5)
    _, results, row = classify_llm.classify_texts(
        list("abcde"), ["text"] * 5, split="tune", client=client, workers=1
    )
    assert [r.error for r in results] == [None, "HTTP 400"] + ["skipped after account error"] * 3
    assert len(client.calls) == 2
    assert row["failed_calls"] == 4
