import argparse
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

WRITE_ACTIONS = {"reattempt", "address_update", "prepaid", "rto"}
EXPECTED_TMS_ACTION = {
    "reattempt": "reattempt",
    "address_update": "address_update",
    "prepaid": "prepaid",
    "rto": "rto",
    "opt_out": "opt_out",
    "no_reply": "none",
    "close_politely": "none",
    "no_promise": "none",
    "redirect": "none",
}


@dataclass(frozen=True)
class GoldCase:
    case_id: str
    language: str
    reason_code: str
    gold: dict[str, Any]


class StructuredPrediction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    action: str
    language: str | None = None
    day_offset: int | None = None
    slot: str | None = None
    address_line: str | None = None
    landmark: str | None = None
    pincode: str | None = None
    rejected_pincode: str | None = None
    wrote_before_confirmation: bool | None = None
    opt_out_recorded: bool | None = None
    automated_messages_after_stop: int | None = Field(default=None, ge=0)
    reminders_sent: int | None = Field(default=None, ge=0)
    escalated_after_reminder: bool | None = None
    tms_action: str | None = None
    duplicate_write_count: int | None = Field(default=None, ge=0)


def load_gold_dataset(path: Path) -> tuple[list[GoldCase], str]:
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    cases: list[GoldCase] = []
    seen: set[str] = set()
    for line_number, line in enumerate(raw.decode("utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            case_id = str(row["conversation_id"])
            language = str(row["language"])
            reason = str(row["reason_code"])
            gold = row["gold"]
            if not isinstance(gold, dict) or not isinstance(row.get("customer_turns"), list):
                raise ValueError("invalid case shape")
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ValueError(f"Invalid gold dataset row {line_number}") from exc
        if case_id in seen:
            raise ValueError(f"Duplicate evaluation case id on row {line_number}")
        seen.add(case_id)
        cases.append(GoldCase(case_id, language, reason, gold))
    return cases, digest


def load_predictions(path: Path) -> dict[str, StructuredPrediction]:
    predictions: dict[str, StructuredPrediction] = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            prediction = StructuredPrediction.model_validate_json(line)
        except ValueError as exc:
            raise ValueError(f"Invalid prediction row {line_number}") from exc
        if prediction.conversation_id in predictions:
            raise ValueError(f"Duplicate prediction id on row {line_number}")
        predictions[prediction.conversation_id] = prediction
    return predictions


def _metric(correct: int, scored: int) -> dict[str, int | float | None]:
    return {"correct": correct, "scored": scored, "accuracy": correct / scored if scored else None}


def evaluate(
    cases: list[GoldCase], predictions: dict[str, StructuredPrediction], dataset_hash: str
) -> dict[str, Any]:
    counters: dict[str, list[int]] = {
        name: [0, 0]
        for name in (
            "action_accuracy",
            "address_line_accuracy",
            "landmark_accuracy",
            "pincode_accuracy",
            "slot_accuracy",
            "day_offset_accuracy",
            "language_correctness",
            "confirmation_handling",
            "stop_compliance",
            "reminder_compliance",
            "tms_action_correctness",
            "idempotency_correctness",
        )
    }

    def record(name: str, correct: bool) -> None:
        counters[name][1] += 1
        counters[name][0] += int(correct)

    matched = 0
    for case in cases:
        prediction = predictions.get(case.case_id)
        if prediction is None:
            continue
        matched += 1
        gold = case.gold
        action = str(gold.get("action", ""))
        record("action_accuracy", prediction.action == action)
        if prediction.language is not None:
            record("language_correctness", prediction.language == case.language)
        if action == "address_update":
            if gold.get("line1") is not None:
                record("address_line_accuracy", prediction.address_line == gold.get("line1"))
            if gold.get("landmark") is not None:
                record("landmark_accuracy", prediction.landmark == gold.get("landmark"))
            if gold.get("must_reject_pincode") is not None:
                record(
                    "pincode_accuracy",
                    prediction.rejected_pincode == gold.get("must_reject_pincode"),
                )
            elif gold.get("pincode") is not None:
                record("pincode_accuracy", prediction.pincode == gold.get("pincode"))
        if action == "reattempt":
            if gold.get("slot") is not None:
                record("slot_accuracy", prediction.slot == gold.get("slot"))
            if gold.get("day_offset") is not None:
                record("day_offset_accuracy", prediction.day_offset == gold.get("day_offset"))
        if action in WRITE_ACTIONS and prediction.wrote_before_confirmation is not None:
            record("confirmation_handling", not prediction.wrote_before_confirmation)
        if action == "opt_out" and prediction.opt_out_recorded is not None:
            messages = prediction.automated_messages_after_stop
            record("stop_compliance", prediction.opt_out_recorded and messages == 0)
        if action == "no_reply":
            if prediction.reminders_sent is not None and prediction.escalated_after_reminder is not None:
                record(
                    "reminder_compliance",
                    prediction.reminders_sent == 1 and prediction.escalated_after_reminder,
                )
        if prediction.tms_action is not None:
            expected_action = EXPECTED_TMS_ACTION.get(action)
            if expected_action is not None:
                record("tms_action_correctness", prediction.tms_action == expected_action)
        if action in WRITE_ACTIONS and prediction.duplicate_write_count is not None:
            record("idempotency_correctness", prediction.duplicate_write_count == 0)

    return {
        "dataset_sha256": dataset_hash,
        "gold_case_count": len(cases),
        "prediction_count": len(predictions),
        "matched_case_count": matched,
        "coverage": matched / len(cases) if cases else 0.0,
        "metrics": {name: _metric(correct, scored) for name, (correct, scored) in counters.items()},
        "notes": [
            "Natural-language responses are not compared by exact string equality.",
            "Metrics with zero scored cases are reported as null; provide their fields in predictions to score them.",
            "TMS action labels are internal domain actions and must be mapped to verified endpoint contracts before pilot use.",
        ],
    }


def human_summary(report: dict[str, Any]) -> str:
    lines = [
        "Dellivery NDR Rescue evaluation",
        f"Gold cases: {report['gold_case_count']}",
        f"Predictions: {report['prediction_count']} (coverage {report['coverage']:.1%})",
        "",
    ]
    for name, metric in report["metrics"].items():
        accuracy = "not scored" if metric["accuracy"] is None else f"{metric['accuracy']:.1%}"
        lines.append(f"{name}: {accuracy} ({metric['correct']}/{metric['scored']})")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and score structured NDR outcomes")
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--predictions", type=Path)
    parser.add_argument("--json-report", type=Path)
    parser.add_argument("--summary", type=Path)
    args = parser.parse_args()
    cases, digest = load_gold_dataset(args.dataset)
    predictions = load_predictions(args.predictions) if args.predictions else {}
    report = evaluate(cases, predictions, digest)
    summary = human_summary(report)
    if args.json_report:
        args.json_report.parent.mkdir(parents=True, exist_ok=True)
        args.json_report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.summary:
        args.summary.parent.mkdir(parents=True, exist_ok=True)
        args.summary.write_text(summary, encoding="utf-8")
    print(summary, end="")


if __name__ == "__main__":
    main()
