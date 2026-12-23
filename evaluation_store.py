"""Read the immutable evaluation reports written by the local evaluation runner."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "experiments" / "phase8"
RUN_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,60}")


def read_run(run_id):
    if not RUN_ID.fullmatch(run_id):
        return None
    path = ROOT / f"run-{run_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def list_runs():
    summaries = []
    for path in ROOT.glob("run-*.json"):
        report = read_run(path.stem.removeprefix("run-"))
        if report:
            summaries.append({key: value for key, value in report.items() if key != "questions"})
    return sorted(summaries, key=lambda item: (item["created_at"], item["id"]), reverse=True)
