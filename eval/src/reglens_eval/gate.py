"""The CI quality gate (plan D4).

  python -m reglens_eval.gate retrieval              blocking: exit 1 if a gate fails
  python -m reglens_eval.gate answers --from FILE    report only (nightly), never exits 1

Thresholds live in eval/quality_gates.yaml (reviewed by a person). Retrieval runs on the
dev split only: the held-out split is never used to gate or tune. Results are printed as a
Markdown table, and also written to $GITHUB_STEP_SUMMARY when running in GitHub Actions.
"""

import argparse
import json
import logging
import os
import statistics
from dataclasses import dataclass
from pathlib import Path

import yaml

GATES = Path(__file__).resolve().parents[2] / "quality_gates.yaml"


@dataclass
class Check:
    name: str
    value: float | None
    baseline: float
    minimum: float
    max_drop: float

    @property
    def floor(self) -> float:
        return max(self.minimum, self.baseline - self.max_drop)

    @property
    def ok(self) -> bool:
        return self.value is not None and self.value >= self.floor - 1e-9


def load_gates(path: Path = GATES) -> dict:  # type: ignore[type-arg]
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def check(section: dict, values: dict[str, float]) -> list[Check]:  # type: ignore[type-arg]
    return [
        Check(name, values.get(name), g["baseline"], g["min"], g["max_drop"])
        for name, g in section["metrics"].items()
    ]


def table(title: str, checks: list[Check], blocking: bool) -> str:
    lines = [
        f"### {title} ({'blocking' if blocking else 'report only'})",
        "",
        "| Metric | Now | Baseline | Must be at least | Result |",
        "|---|---|---|---|---|",
    ]
    for c in checks:
        now = "missing" if c.value is None else f"{c.value:.1%}"
        lines.append(
            f"| {c.name} | {now} | {c.baseline:.1%} | {c.floor:.1%} | "
            f"{'pass' if c.ok else 'FAIL'} |"
        )
    return "\n".join(lines)


def _publish(text: str) -> None:
    print(text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text + "\n\n")


def retrieval_values(split: str, modes: list[str]) -> dict[str, float]:
    from sqlalchemy.orm import sessionmaker

    from reglens_core.db import make_engine
    from reglens_core.retrieval import default_embedder
    from reglens_eval.retrieval_eval import evaluate, load_questions

    engine = make_engine()
    try:
        results = evaluate(
            sessionmaker(bind=engine), load_questions(split), default_embedder(), None, modes
        )
    finally:
        engine.dispose()
    values: dict[str, float] = {}
    for r in results:
        values[f"{r.mode}.recall@5"] = statistics.fmean(r.recall)
        values[f"{r.mode}.mrr@5"] = statistics.fmean(r.mrr)
        values[f"{r.mode}.strict_recall@5"] = statistics.fmean(r.recall_strict)
        if r.misses:
            print(f"{r.mode} misses: " + "; ".join(r.misses))
    return values


def main(argv: list[str] | None = None) -> int:
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    logging.disable(logging.WARNING)
    p = argparse.ArgumentParser(prog="gate")
    p.add_argument("kind", choices=["retrieval", "answers"])
    p.add_argument("--from", dest="source", help="answers: metrics JSON from answer_eval")
    args = p.parse_args(argv)
    gates = load_gates()
    if gates["split"] != "dev":
        raise SystemExit("quality gates run on the dev split only")

    if args.kind == "retrieval":
        section = gates["retrieval"]
        modes = sorted({name.split(".")[0] for name in section["metrics"]})
        checks = check(section, retrieval_values(gates["split"], modes))
        _publish(table("Retrieval quality gate", checks, section["blocking"]))
        failed = [c.name for c in checks if not c.ok]
        if failed and section["blocking"]:
            print(f"\nGate failed: {', '.join(failed)}. Fix retrieval, or change the baseline")
            print("in eval/quality_gates.yaml with a reason in the commit message.")
            return 1
        return 0

    section = gates["answers"]
    if not args.source or not Path(args.source).exists():
        _publish("### Answer quality (report only)\n\nNo answer metrics: the LLM run was skipped.")
        return 0
    values = json.loads(Path(args.source).read_text(encoding="utf-8"))
    checks = check(section, {k: v for k, v in values.items() if isinstance(v, int | float)})
    note = ""
    if values.get("unavailable"):
        note = f"\n\n{values['unavailable']} questions hit free-tier limits: numbers are partial."
    _publish(table("Answer quality", checks, section["blocking"]) + note)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
