"""Durable case agent transitions. Model calls run outside database transactions."""

import logging
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import SQLAlchemyError

from agent_tools import plan_action, prepare_followup
from activity_clock import activity_time
from models import docs, workflow_runs as runs


ACTIVE = ("queued", "running", "awaiting_approval", "failed")
STEPS = {
    "inspect": ("Inspect case", "Load case · check forms · validate fields · retrieve evidence", "plan"),
    "plan": ("Recommend action", "Select administrative action · bounded local planner", "prepare"),
    "prepare": ("Prepare for approval", "Summarize findings · prepare simulated follow-up", "review"),
}
LOG = logging.getLogger(__name__)


class Decision(BaseModel):
    command_id: UUID
    revision: int = Field(ge=1)
    operation: Literal["approve", "reject", "edit", "request_revision", "retry"]
    note: str = Field(default="", max_length=300)
    draft: str = Field(default="", max_length=3000)
    style: Literal["brief", "standard"] | None = None


def iso(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat(timespec="milliseconds")


def snapshot(connection, key):
    return [dict(row) for row in connection.execute(
        select(docs.c.id, docs.c.name, docs.c.kind, docs.c.current_version.label("version"))
        .where(docs.c.cid == key).order_by(docs.c.position, docs.c.id)
    ).mappings()]


def current_workflow(connection, key, versions):
    row = connection.execute(select(runs.c.id, runs.c.status, runs.c.state, runs.c.revision)
                             .where(runs.c.case_id == key)
                             .order_by(runs.c.created_at.desc(), runs.c.id.desc()).limit(1)).mappings().first()
    if row and row["status"] != "stale" and row["state"]["document_versions"] == versions:
        return {"run_id": row["id"], "status": row["status"], "revision": row["revision"]}
    return None


def store(connection, row, state, **changes):
    now = activity_time()
    changes.update(state=state, revision=row["revision"] + 1, updated_at=now)
    connection.execute(runs.update().where(runs.c.id == row["id"], runs.c.case_id == row["case_id"]).values(**changes))
    return {**row, **changes}


def close_step(entry, now, outcome, **details):
    elapsed = max(0, (now - entry["started_timestamp"]) * 1000)
    entry.update(finished_at=iso(now), duration_ms=round(elapsed, 1), outcome=outcome, **details)


def mark_stale(connection, row, event):
    state = row["state"]
    now = activity_time()
    if row["status"] == "running":
        close_step(state["timeline"][-1], now, "invalidated")
    state["failure"] = "Documents changed. Run the agent using the current versions."
    state["timeline"].append({
        "step": "Invalidate recommendation", "tool": "Compare document versions",
        "started_at": iso(now), "finished_at": iso(now), "duration_ms": 0, "outcome": "documents_changed",
    })
    event(connection, row["case_id"], f"Case agent {row['id'][:8]} invalidated by a document change")
    return store(connection, row, state, status="stale", lease_id=None, lease_until=None)


def invalidate_workflows(connection, key, event):
    rows = connection.execute(select(runs).where(runs.c.case_id == key, runs.c.status.in_(ACTIVE))).mappings().all()
    for row in rows:
        mark_stale(connection, row, event)


def public(row):
    state = row["state"]
    return {
        "id": row["id"], "case_id": row["case_id"], "status": row["status"], "step": row["step"],
        "revision": row["revision"], "created_at": iso(row["created_at"]), "updated_at": iso(row["updated_at"]),
        **{key: state.get(key) for key in (
            "document_versions", "completed_steps", "packet", "plan", "draft", "timeline",
            "failure", "retry_count", "workflow_ms", "simulated_outcome",
        )},
        "decisions": [{key: value for key, value in entry.items() if key != "request"}
                      for entry in state["decisions"]],
    }


def runnable(now):
    return or_(runs.c.status == "queued", and_(runs.c.status == "running", runs.c.lease_until <= now))


class CaseWorkflow:
    def __init__(self, transaction, require_case, load_context, event, provider):
        self.transaction = transaction
        self.require_case = require_case
        self.load_context = load_context
        self.event = event
        self.provider = provider

    def list(self, key):
        with self.transaction() as connection:
            self.require_case(connection, key)
            rows = connection.execute(select(
                runs.c.id, runs.c.status, runs.c.created_at, runs.c.updated_at,
            ).where(runs.c.case_id == key).order_by(runs.c.created_at.desc(), runs.c.id.desc()).limit(50)).mappings()
            return [{**row, "created_at": iso(row["created_at"]), "updated_at": iso(row["updated_at"])} for row in rows]

    def get(self, key, run_id):
        with self.transaction() as connection:
            return public(self._get(connection, key, run_id))

    def _get(self, connection, key, run_id):
        row = connection.execute(select(runs).where(runs.c.case_id == key, runs.c.id == run_id)).mappings().first()
        if row is None:
            raise HTTPException(404, "Workflow unavailable")
        return row

    def start(self, key):
        with self.transaction(write=True) as connection:
            self.require_case(connection, key)
            versions = snapshot(connection, key)
            latest = connection.execute(select(runs).where(runs.c.case_id == key)
                                        .order_by(runs.c.created_at.desc(), runs.c.id.desc()).limit(1)).mappings().first()
            if latest and latest["state"]["document_versions"] == versions and latest["status"] != "stale":
                return public(latest)
            if latest and latest["status"] in ACTIVE:
                mark_stale(connection, latest, self.event)
            now = activity_time()
            state = {
                "document_versions": versions, "completed_steps": [], "timeline": [], "decisions": [],
                "retry_count": 0, "cycle_started": now,
            }
            row = {
                "id": uuid4().hex, "case_id": key, "status": "queued", "step": "inspect", "revision": 1,
                "created_at": now, "updated_at": now, "state": state,
            }
            connection.execute(runs.insert().values(**row))
            self.event(connection, key, f"Case agent {row['id'][:8]} queued")
            return public(row)

    def decide(self, key, run_id, command):
        payload = command.model_dump(mode="json")
        operation = command.operation
        with self.transaction(write=True) as connection:
            row = self._get(connection, key, run_id)
            state, status = row["state"], row["status"]
            previous = next((decision for decision in state["decisions"]
                             if decision["command_id"] == payload["command_id"]), None)
            if previous is not None:
                if previous["request"] != payload:
                    raise HTTPException(409, "This decision ID was already used.")
                return public(row)
            if (operation, status) in {("approve", "approved"), ("reject", "rejected")}:
                return public(row)
            if row["revision"] != command.revision:
                raise HTTPException(409, "The workflow changed. Refresh the current run.")
            allowed = {
                "awaiting_approval": {"approve", "reject", "edit", "request_revision"},
                "rejected": {"request_revision"}, "failed": {"retry"},
            }
            if operation not in allowed.get(status, ()):
                raise HTTPException(409, "This action is unavailable for the current workflow state.")
            if state["document_versions"] != snapshot(connection, key):
                return public(mark_stale(connection, row, self.event))
            now = activity_time()
            details = {"command_id": payload["command_id"], "operation": operation, "at": iso(now),
                       "note": command.note.strip(), "request": payload}
            changes = {}
            if operation == "edit":
                if state.get("draft") is None or not command.draft.strip():
                    raise HTTPException(400, "Enter a follow-up draft.")
                details["previous_draft"], state["draft"] = state["draft"], command.draft.strip()
            elif operation == "request_revision":
                if state.get("draft") is None:
                    raise HTTPException(409, "This recommendation has no follow-up draft to revise.")
                details["previous_draft"] = state["draft"]
                previous_style = state["plan"]["draft_style"]
                state["requested_style"] = command.style or ("brief" if previous_style == "standard" else "standard")
                state.update(plan=None, draft=None, workflow_ms=None, cycle_started=now, completed_steps=["inspect"])
                changes.update(status="queued", step="plan")
            elif operation == "retry":
                state.update(failure=None, retry_count=state["retry_count"] + 1)
                changes["status"] = "queued"
            else:
                changes["status"] = "approved" if operation == "approve" else "rejected"
                if operation == "approve":
                    state["simulated_outcome"] = {
                        "action": state["plan"]["action"], "draft": state.get("draft"), "at": iso(now),
                    }
            state["decisions"].append(details)
            label = {"edit": "draft edited", "request_revision": "revision requested", "retry": "retry queued",
                     "approve": "approved (simulated)", "reject": "rejected"}[operation]
            self.event(connection, key, f"Case agent {run_id[:8]} {label}")
            return public(store(connection, row, state, **changes))

    def claim(self):
        with self.transaction() as connection:
            if not connection.scalar(select(runs.c.id).where(runnable(activity_time())).limit(1)):
                return None
        with self.transaction(write=True) as connection:
            now = activity_time()
            row = connection.execute(select(runs).where(runnable(now))
                                     .order_by(runs.c.updated_at, runs.c.id).limit(1)).mappings().first()
            if row is None:
                return None
            if row["state"]["document_versions"] != snapshot(connection, row["case_id"]):
                mark_stale(connection, row, self.event)
                return None
            state = row["state"]
            if row["status"] == "running":
                close_step(state["timeline"][-1], now, "interrupted", error="Worker lease expired.")
                state["retry_count"] += 1
            title, tool, _ = STEPS[row["step"]]
            state["timeline"].append({
                "step": title, "tool": tool, "started_at": iso(now), "started_timestamp": now,
                "outcome": "running", "attempt": sum(item["step"] == title for item in state["timeline"]) + 1,
            })
            timeout = getattr(self.provider(), "timeout", 90)
            lease = max(45, (timeout if isinstance(timeout, (int, float)) else 90) + 15)
            return store(connection, row, state, status="running", lease_id=uuid4().hex, lease_until=now + lease)

    def execute(self, row):
        key, state = row["case_id"], row["state"]
        if row["step"] == "inspect":
            with self.transaction() as connection:
                packet = self.load_context(connection, key).packet
            evidence = [entry["citation"] for entry in packet["summary"][:3]]
            evidence += [entry["citation"] for item in packet["conflicts"] for entry in item["values"][:2]]
            documents, missing, conflicts = packet["document_count"], len(packet["missing"]), len(packet["conflicts"])
            return {"packet": packet}, {"evidence": evidence, "summary": (
                f"{documents} {'document' if documents == 1 else 'documents'} · "
                f"{missing} missing {'category' if missing == 1 else 'categories'} · "
                f"{conflicts} {'field' if conflicts == 1 else 'fields'} with competing values"
            )}
        if row["step"] == "plan":
            plan = plan_action(state["packet"], self.provider(), state.get("requested_style"))
            return {"plan": plan}, {"summary": plan["recommendation"], "model": plan["model"]}
        draft = prepare_followup(state["packet"], state["plan"])
        return {"draft": draft}, {"summary": "Follow-up draft prepared." if draft else "Handoff prepared."}

    def finish(self, claimed, output=None, details=None, error=None):
        with self.transaction(write=True) as connection:
            row = self._get(connection, claimed["case_id"], claimed["id"])
            if row["status"] != "running" or row["lease_id"] != claimed["lease_id"]:
                return
            state, key = row["state"], row["case_id"]
            if state["document_versions"] != snapshot(connection, key):
                mark_stale(connection, row, self.event)
                return
            now = activity_time()
            if error:
                close_step(state["timeline"][-1], now, "failed", error=error)
                state["failure"] = error
                store(connection, row, state, status="failed", lease_id=None, lease_until=None)
                self.event(connection, key, f"Case agent {row['id'][:8]} failed")
                return
            state.update(output)
            state["completed_steps"].append(row["step"])
            outcome = "fallback" if details.get("model", {}).get("error") else "complete"
            close_step(state["timeline"][-1], now, outcome, **details)
            next_step = STEPS[row["step"]][2]
            status = "queued"
            if next_step == "review":
                status = "awaiting_approval"
                state["workflow_ms"] = round((now - state["cycle_started"]) * 1000, 1)
                self.event(connection, key, f"Case agent {row['id'][:8]} awaiting human approval")
            store(connection, row, state, status=status, step=next_step, lease_id=None, lease_until=None)

    def advance(self):
        claim = self.claim()
        if claim is None:
            return False
        try:
            output, details = self.execute(claim)
        except Exception as error:
            LOG.warning("Case agent step failed: %s", type(error).__name__)
            self.finish(claim, error=f"Step failed ({type(error).__name__}).")
        else:
            self.finish(claim, output, details)
        return True

    def worker(self, stop):
        while not stop.is_set():
            try:
                if self.advance():
                    continue
            except SQLAlchemyError as error:
                LOG.warning("Case agent storage unavailable: %s", type(error).__name__)
            stop.wait(0.3)
