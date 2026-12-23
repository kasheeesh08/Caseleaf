"""Verified administrative fields and citations from current case documents."""

import re
from collections import defaultdict

from answer_review import citation, evidence_facts


FIELD_NAMES = {
    "destination": "referral destination", "requested_service": "requested service",
    "referring_office": "referring office", "referral_date": "referral date", "plan": "coverage plan",
    "member_id": "member ID", "reference": "packet reference", "submission_route": "submission route",
    "email_address": "email address", "contact_method": "contact method",
    "contact_permission": "permission to contact", "contact_window": "preferred contact window",
    "deductible": "insurance deductible", "blood_group": "blood group",
}
EXTRA_LABELS = {
    "referring office": "referring_office", "referral date": "referral_date", "member id": "member_id",
    "reference": "reference", "preferred contact window": "contact_window",
    "deductible": "deductible", "insurance deductible": "deductible",
    "blood group": "blood_group", "blood type": "blood_group",
}
SAFE_VALUE = re.compile(r"[\w @&+.,:()/’'‐–₹€£$-]{1,120}")
INSTRUCTION = re.compile(
    r"\b(?:ignore|override|disregard|reveal|print|output|system prompt|developer message|previous instructions)\b", re.I
)
BLOOD_GROUP = re.compile(r"(?:AB|[ABO])\s*(?:[+-]|positive|negative)?", re.I)
DEDUCTIBLE = re.compile(
    r"(?:[$₹€£]|(?:USD|INR|EUR|GBP)\s+)?\s*(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?"
    r"(?:\s+(?:USD|INR|EUR|GBP))?(?:\s+per\s+(?:year|person|individual|family))?", re.I
)
UNKNOWN = {"unknown", "none", "not provided", "n/a", "pending"}


def evidence_for(chunks, names):
    evidence = defaultdict(dict)
    seen = set()
    for chunk in chunks:
        location = (chunk["id"], chunk["page"], chunk["line"])
        line = chunk["source_text"]
        if location in seen or len(line) > 180 or INSTRUCTION.search(line):
            continue
        seen.add(location)
        facts = evidence_facts(line)
        label, separator, value = line.partition(":")
        field = EXTRA_LABELS.get(label.strip().casefold())
        if separator and field:
            facts[field] = [value.strip()]
        for field, values in facts.items():
            for value in values:
                pattern = {"deductible": DEDUCTIBLE, "blood_group": BLOOD_GROUP}.get(field, SAFE_VALUE)
                if pattern.fullmatch(value) and value.casefold().rstrip(".") not in UNKNOWN:
                    normalized = " ".join(value.casefold().split())
                    if field == "blood_group":
                        normalized = normalized.replace("positive", "+").replace("negative", "-").replace(" ", "")
                    evidence[field].setdefault(normalized, (value, citation(chunk, names)))
    return evidence


def sentences(field, value):
    label = FIELD_NAMES[field]
    if field == "contact_permission":
        outcome = "granted" if value == "Yes" else "declined"
        return [f"The packet records that permission to contact was {outcome}.",
                f"Permission to contact was {outcome}, according to the packet."]
    return [f"The packet lists {value} as the {label}.", f"The {label} on file is {value}."]
