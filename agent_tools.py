"""Administrative tools with versioned evidence and a bounded model planner."""

import json
import time
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from llm import InvalidModelResponse, ModelTimeout, ModelUnavailable
from answer_cache import ms
from case_evidence import FIELD_NAMES, evidence_for, sentences
from retrieval import retrieval_chunks


def check_completeness(checklist):
    return [row["kind"] for row in checklist if row["status"] == "Missing"]


REQUIRED_EVIDENCE = {
    "Destination": "destination", "Requested service": "requested_service",
    "Plan": "plan", "Member ID": "member_id",
    "Contact preference": "contact_method", "Consent recorded": "contact_permission",
}


def validate_fields(checklist, evidence):
    flagged = []
    for row in checklist:
        if row["status"] == "Missing":
            continue
        issues = list(row["issues"])
        for label, (value, _) in row["values"].items():
            field = REQUIRED_EVIDENCE.get(label)
            if field and " ".join(value.casefold().split()) not in evidence.get(field, {}):
                issues.append(f"Unverified {label}")
        if issues:
            flagged.append({"kind": row["kind"], "issues": issues})
    return flagged


def detect_conflicts(evidence):
    return [
        {"field": FIELD_NAMES[field], "values": [
            {"value": value, "citation": source} for value, source in list(matches.values())[:8]
        ], "value_count": len(matches)}
        for field, matches in evidence.items() if len(matches) > 1
    ]


def summarize_case(evidence):
    summary = []
    for field in FIELD_NAMES:
        matches = evidence.get(field, {})
        if len(matches) == 1:
            value, citation = next(iter(matches.values()))
            summary.append({"text": sentences(field, value)[0], "citation": citation})
    return summary[:8]


@dataclass(frozen=True)
class CaseContext:
    case: dict
    checklist: list
    evidence: dict
    packet: dict
    workflow: dict | None
    citation_labels: dict = field(default_factory=dict)


def build_case_context(case, documents, checklist, workflow=None, timings=None):
    started = time.perf_counter()
    names = {doc["id"]: doc["name"] for doc in documents}
    chunks = retrieval_chunks(documents, provenance=True)
    if timings is not None:
        timings["evidence_retrieval_ms"] = ms(started)
    verified = time.perf_counter()
    evidence = evidence_for(chunks, names)
    # Blood group can be looked up explicitly, without influencing administrative handoff decisions.
    admin_evidence = {field: matches for field, matches in evidence.items() if field != "blood_group"}
    issues = validate_fields(checklist, admin_evidence)
    issues_by_kind = {row["kind"]: row["issues"] for row in issues}
    checklist = [{**row, "status": "Review", "issues": issues_by_kind[row["kind"]]}
                 if row["kind"] in issues_by_kind else row for row in checklist]
    packet = {
        "missing": check_completeness(checklist), "field_issues": issues,
        "conflicts": detect_conflicts(admin_evidence), "summary": summarize_case(admin_evidence),
        "document_count": len(documents),
    }
    if timings is not None:
        timings["evidence_validation_ms"] = ms(verified)
    labels = {}
    for index, doc in enumerate(documents, 1):
        category = doc['kind'] if doc['kind'] in {'Referral', 'Coverage', 'Intake'} else 'Document'
        position = doc.get('position')
        ordinal = position if isinstance(position, int) and position > 0 else index
        labels[doc['id']] = f'{category} document {ordinal}'
    return CaseContext(case, checklist, evidence, packet, workflow, labels)


RECOMMENDATIONS = {
    "handoff": (
        "Review the completed packet for administrative handoff.",
        "Confirm the packet is ready for an internal handoff.",
    ),
    "request_forms": (
        "Prepare a follow-up for all missing form categories.",
        "Ask staff to obtain the missing forms before the handoff.",
    ),
    "resolve_conflicts": (
        "Reconcile the competing source values before relying on them.",
        "Ask staff to verify the current values before continuing the handoff.",
    ),
    "verify_fields": (
        "Obtain enough information to verify the flagged administrative fields.",
        "Ask staff to complete verification before the handoff.",
    ),
}


def recommend_action(packet):
    if packet["conflicts"]:
        return "conflicts", "resolve_conflicts"
    if not packet["summary"]:
        return "insufficient_evidence", "verify_fields"
    if packet["missing"]:
        return "missing_documents", "request_forms"
    if packet["field_issues"]:
        return "insufficient_evidence", "verify_fields"
    return "complete", "handoff"


def recommendation_text(packet, action):
    if action == "request_forms":
        forms = [f"{kind} form" for kind in packet["missing"]]
        return "Request the " + " and ".join(forms) + "."
    return RECOMMENDATIONS[action][0]


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: str
    recommendation: str
    draft_style: Literal["brief", "standard"]


def plan_action(packet, provider, requested_style=None):
    branch, action = recommend_action(packet)
    wording = (recommendation_text(packet, action), RECOMMENDATIONS[action][1])
    styles = [requested_style] if requested_style else ["brief", "standard"]
    plan = Plan(action=action, recommendation=wording[0], draft_style=styles[-1])
    model = {"used": False, "ms": None, "tokens": 0, "error": None}
    health = provider.health()
    if not health["available"]:
        model["error"] = health["status"]
    else:
        schema = Plan.model_json_schema()
        schema["properties"]["action"]["enum"] = [action]
        schema["properties"]["recommendation"]["enum"] = list(wording)
        schema["properties"]["draft_style"]["enum"] = styles
        # Only trusted tool classifications reach the model. Values and citations stay in the run.
        prompt = json.dumps({
            "branch": branch, "missing_form_categories": packet["missing"],
            "conflict_fields": [item["field"] for item in packet["conflicts"]],
            "unverified_form_categories": [item["kind"] for item in packet["field_issues"]],
            "action": action, "permitted_recommendations": wording, "draft_styles": styles,
        })
        start = time.perf_counter()
        try:
            response = provider.generate(
                "You are an administrative referral planner. Return the supplied action, one exact "
                "permitted recommendation, and one permitted draft style. Return JSON only.",
                prompt, schema,
            )
            candidate = Plan.model_validate_json(response.text)
            if candidate.action != action or candidate.recommendation not in wording or candidate.draft_style not in styles:
                raise InvalidModelResponse
            plan = candidate
            model.update(used=True, tokens=response.tokens)
        except ModelTimeout:
            model["error"] = "model_timeout"
        except ModelUnavailable:
            model["error"] = "model_unavailable"
        except (InvalidModelResponse, ValidationError):
            model["error"] = "model_response_rejected"
        finally:
            model["ms"] = round((time.perf_counter() - start) * 1000, 1)
    return {"branch": branch, **plan.model_dump(), "model": model}


def prepare_followup(packet, plan):
    if plan["action"] == "handoff":
        return None
    requests = []
    if packet["missing"]:
        forms = [f"{kind.lower()} form" for kind in packet["missing"]]
        names = forms[0] if len(forms) == 1 else " and ".join(forms) if len(forms) == 2 else ", ".join(forms[:-1]) + ", and " + forms[-1]
        requests.append(f"Please provide the {names}.")
    if packet["conflicts"]:
        fields = ", ".join(item["field"] for item in packet["conflicts"])
        requests.append(f"Please confirm the current values for {fields}.")
    if packet["field_issues"]:
        groups = ", ".join(item["kind"].lower() for item in packet["field_issues"])
        forms = "form" if len(packet["field_issues"]) == 1 else "forms"
        requests.append(f"Please verify the flagged fields in the {groups} {forms}.")
    if not requests:
        requests.append("Please provide a readable referral packet with verifiable administrative fields.")
    if plan["draft_style"] == "brief":
        return " ".join(requests)
    return "Hello referral team,\n\n" + "\n".join(requests) + "\n\nThank you."
