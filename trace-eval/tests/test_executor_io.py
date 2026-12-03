"""Read saved model answers independently of the operating system's default text encoding."""

import json

from traceeval.experiment.executor import read_jsonl


def test_jsonl_accepts_utf8_model_text(tmp_path):
    answer = {"content": "A ‘café’ and a \u201dquoted\u201d answer: 日本語"}
    path = tmp_path / "cassette.jsonl"
    path.write_text(json.dumps(answer, ensure_ascii=False) + "\n", encoding="utf-8")
    assert read_jsonl(path) == [answer]
