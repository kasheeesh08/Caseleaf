"""Build a fresh synthetic Phase 9.1 SQLite workspace without model calls."""

import argparse
import os
from datetime import datetime, timezone
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from activity_clock import activity_clock


CASES = (
    (1045, "Leena Rao", "Initial consultation", "Maple Clinic", "Juniper Select", ("Referral", "Intake")),
    (1046, "Noah Rivera", "Records review", "Birch Center", "Bay Standard", ("Referral", "Coverage", "Intake")),
    (1047, "Sofia Martin", "Follow-up visit", "Elm Clinic", "Orchard Plus", ("Referral", "Coverage", "Intake")),
    (1048, "Amara Okafor", "Initial consultation", "Alder Clinic", "Cypress Basic", ("Referral", "Coverage", "Intake")),
    (1049, "Mina Kapoor", "Records review", "Spruce Office", "Grove Plus", ("Referral", "Coverage")),
    (1050, "Julian Park", "Follow-up visit", "Magnolia Center", "Lake Select", ("Referral", "Coverage", "Intake")),
    (1051, "Elena Santos", "Initial consultation", "Willow Clinic", "Bay Standard", ("Referral", "Intake")),
)


class SeedPlanner:
    def health(self):
        return {"available": False, "status": "deterministic_demo_seed"}


def write_demo():
    from app import (
        CaseWorkflow, Decision, DocumentCorrection, case_rows, correct_document, db, fixture,
        insert_ordered, kinds, load_case_context, put, record_event, require_case,
    )

    correction = None
    with db(write=True) as connection:
        for number, name, service, clinic, plan, included in CASES:
            key = f"CL-{number}"
            insert_ordered(connection, case_rows, id=key, name=name)
            for kind, body in zip(kinds, fixture(number, name, service, clinic, plan)):
                if kind not in included:
                    continue
                name = f"{kind} form.txt"
                if number == 1048 and kind == "Referral":
                    put(connection, key, kind, name, body.replace("Alder Clinic", "Alder Office"))
                    correction = (key, body.replace("Referring office:", "Routing note: Reviewed by referrals\nReferring office:"))
                else:
                    put(connection, key, kind, name, body)
                if number == 1046 and kind == "Coverage":
                    put(connection, key, kind, "Updated coverage letter.txt", body.replace(plan, "Bay Plus"))

    key, revised_text = correction
    with db() as connection:
        document = next(item for item in load_case_context(connection, key).packet["summary"]
                        if item["citation"]["name"] == "Referral form.txt")
    correct_document(key, document["citation"]["id"], DocumentCorrection(expected_version=1, pages=[revised_text]))

    agent = CaseWorkflow(db, require_case, load_case_context, record_event, SeedPlanner)
    for key, action, note in (
        ("CL-1042", None, ""),
        ("CL-1046", None, ""),
        ("CL-1047", "approve", "Reviewed the complete synthetic packet for internal handoff."),
        ("CL-1049", "reject", "Hold the simulated follow-up until the referring office confirms the route."),
    ):
        run = agent.start(key)
        while run["status"] in {"queued", "running"} and agent.advance():
            run = agent.get(key, run["id"])
        if run["status"] != "awaiting_approval":
            raise RuntimeError(f"Could not prepare the demonstration workflow for {key}")
        if action:
            agent.decide(key, run["id"], Decision(
                command_id=uuid4(), revision=run["revision"], operation=action, note=note,
            ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".tmp/phase91/demo.sqlite"))
    parser.add_argument("--as-of", type=datetime.fromisoformat, help="Optional ISO 8601 UTC anchor for reproducible activity times.")
    options = parser.parse_args()
    target = options.output.resolve()
    if target.exists():
        parser.error(f"Choose a fresh SQLite path. This destination already exists: {target}")
    if target == Path(__file__).resolve().with_name("cases.sqlite") or target.suffix.lower() != ".sqlite":
        parser.error("Choose a separate .sqlite path for synthetic demonstration data.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="caseleaf-seed-", dir=target.parent) as folder:
        staging = Path(folder) / "seed.sqlite"
        os.environ.pop("DATABASE_URL", None)
        os.environ["CASELEAF_DB"] = str(staging)
        anchor = options.as_of or datetime.now(timezone.utc).replace(second=0, microsecond=0)
        if anchor.tzinfo is None:
            anchor = anchor.replace(tzinfo=timezone.utc)
        ticks = count(anchor.timestamp() - 18 * 3600, 7 * 60)
        with activity_clock(lambda: next(ticks)):
            write_demo()
        os.link(staging, target)
    print(f"Seeded 10 synthetic cases in {target}")


if __name__ == "__main__":
    main()
