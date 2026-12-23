"""Try the current method first and require a matching field before accepting it."""

import re

from retrieval import rank_chunks, tok
from semantic import semantic_rank

# Alias matching won the development-only comparison in selective_experiment.py.
FIELD_RULE = "aliases"
DETAILS = set("deductible copay premium expiration coinsurance limit cost expires address".split())
CONTACT_NUMBER_WORDS = {"call", "phone", "telephone", "dial"}

# Canonical Caseleaf fields and wording from the development packets.
FIELD_GROUPS = [
    (r"\b(clinic|destination)\b|\bwhere\b.*\bintake\b", r"\b(destination|intake location)\b"),
    (r"\b(requested service|treatment|assessed)\b", r"\b(requested service|assessment requested)\b"),
    (r"\b(referring office|who sent|which office)\b", r"\b(referring office|office that sent)\b"),
    (r"\b(plan|insurer)\b", r"\bplan\b"),
    (r"\b(submit|submission|route|routing)\b", r"\b(submission|route|routing)\b"),
    (r"\b(language)\b", r"\blanguage\b"),
    (r"\b(best way|contact preference|contact method)\b", r"\b(contact preference|communication choice)\b"),
    (r"\b(good time|contact window)\b|\bwhen\b.*\bcontact\b", r"\bcontact window\b"),
    (r"\b(consent|permission|approved being contacted)\b", r"\bconsent\b"),
]


def field_name(hit):
    label, separator, _ = hit["text"].partition(":")
    return label.strip().lower() if separator else ""


def required_field(question, terms, rule):
    details = terms & DETAILS
    if details:
        return lambda label: details.issubset(tok(label))
    if "number" in terms and terms & CONTACT_NUMBER_WORDS:
        return lambda label: "number" in tok(label) and bool(set(tok(label)) & CONTACT_NUMBER_WORDS)
    if "appointment" in terms and terms & {"time", "booked"}:
        return lambda label: {"appointment", "time"}.issubset(tok(label))
    if rule == "aliases":
        groups = [label for pattern, label in FIELD_GROUPS if re.search(pattern, question)]
        if groups:
            return lambda label: any(re.search(group, label) for group in groups)
    return None


def selective_rank(chunks, question, *, rule=None, fallback=semantic_rank):
    if not chunks or not question.strip():
        return []
    current = rank_chunks(chunks, question, "guarded")
    return select_ranked(current, question, lambda: fallback(chunks, question), rule=rule)


def select_ranked(current, question, fallback, *, rule=None):
    terms = set(tok(question))
    required = required_field(question.lower(), terms, rule or FIELD_RULE)

    def matches(hit):
        label = field_name(hit)
        if required is not None:
            return required(label)
        field_terms = set(tok(label))
        return bool(field_terms and field_terms.issubset(terms))

    if current and matches(current[0]):
        return [hit for hit in current if matches(hit)]

    hits = fallback()
    return [hit for hit in hits if matches(hit)] if required is not None else hits
