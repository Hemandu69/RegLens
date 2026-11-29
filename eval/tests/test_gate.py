"""The quality gate: a metric fails under its minimum or after too big a drop."""

import json

import pytest

from reglens_eval import gate


def test_floor_is_the_stricter_of_min_and_allowed_drop() -> None:
    c = gate.Check("hybrid.recall@5", 0.84, baseline=0.87, minimum=0.80, max_drop=0.05)
    assert c.floor == pytest.approx(0.82) and c.ok
    assert not gate.Check("x", 0.81, 0.87, 0.80, 0.05).ok  # above min, but dropped too far
    assert not gate.Check("x", 0.79, 0.81, 0.80, 0.05).ok  # within drop, but under min
    assert not gate.Check("x", None, 0.87, 0.80, 0.05).ok  # a missing metric fails


def test_the_reviewed_gates_file_is_valid() -> None:
    gates = gate.load_gates()
    assert gates["split"] == "dev"  # never gate on the held-out split
    assert gates["retrieval"]["blocking"] is True
    assert gates["answers"]["blocking"] is False
    for section in ("retrieval", "answers"):
        for name, g in gates[section]["metrics"].items():
            assert set(g) == {"baseline", "min", "max_drop"}, name
            assert 0 <= g["min"] <= g["baseline"] <= 1, name


def test_retrieval_gate_blocks_and_answers_only_report(
    monkeypatch: pytest.MonkeyPatch, tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:  # type: ignore[no-untyped-def]
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(gate, "retrieval_values", lambda split, modes: {})  # everything missing
    assert gate.main(["retrieval"]) == 1
    assert "FAIL" in summary.read_text(encoding="utf-8")

    bad = tmp_path / "m.json"
    bad.write_text(json.dumps({"citation_hit_rate": 0.1, "unavailable": 3}), encoding="utf-8")
    assert gate.main(["answers", "--from", str(bad)]) == 0  # reported, never blocks
    out = capsys.readouterr().out
    assert "report only" in out and "partial" in out
    assert gate.main(["answers"]) == 0  # skipped LLM run
