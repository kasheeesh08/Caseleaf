"""Review a few supported facts using explicit, case-scoped evidence."""

import re


EMAIL = re.compile(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}", re.I)
CONTACT_ACTION = r"\b(?:contact(?:ed|ing)?|reach(?:ed|ing)?|(?:get|getting) in touch|call(?:ed|ing)?|phone)\b"
SUBMIT_ACTION = r"\b(?:submi(?:t|ssion)\w*|rout(?:e|ing)\w*|filing)\b"
PACKET = r"\b(?:packet|paperwork|referral|form|documents?)\b"

EMAIL_LABEL = re.compile(r"(?:(?:contact|submission|referral) )?email(?: address)?")
ROUTE_LABELS = {
    "submission channel", "submission route", "routing instruction", "routing instructions",
    "filing route", "delivery instruction", "send paperwork via",
}
PERMISSION_LABELS = {
    "consent", "consent recorded", "contact consent", "contact permission", "permission to contact",
    "permission to make contact", "contact permitted", "contact allowed", "staff contact allowed",
    "staff may contact", "consent to contact",
}
METHOD_LABELS = {
    "contact preference", "contact method", "preferred contact method", "communication method",
    "communication preference", "reach by", "best way to get in touch",
}
PACKET_FIELDS = {"destination": "Destination", "plan": "Plan", "requested_service": "Requested service"}
YES = {"yes", "allowed", "granted", "permitted", "given", "agreed"}
NO = {"no", "declined", "denied", "not allowed", "not granted", "not permitted", "refused"}
METHODS = r"\b(?:email|phone|telephone|call|sms|text|portal|mail|letter|in person|video)\b"
ROUTES = r"\b(?:portal|inbox|mailbox|queue|email|fax|gateway|desk|form|courier)\b"
WITHDRAWN = r"\b(?:old address|previous address|do not use|do not email|withdrawn|unconfirmed|not verified)\b"


def requested_fact(question):
    q = " ".join(question.casefold().replace("e-mail", "email").split())
    if re.search(r"\bemail address\b|\bwhich email\b|\bwhat email (?:should|can|do)\b", q):
        return "email_address"
    if re.search(r"\b(?:was|is|did|has|have)\b.*\bconsent\b", q) or (
        re.search(CONTACT_ACTION, q) and re.search(
            r"\b(?:permission|allow\w*|agree\w*|approv\w*|authoriz\w*|okay|ok)\b"
            r"|^(?:can|may|could) (?:we|staff|the team)\b", q
        )
    ):
        return "contact_permission"
    if re.search(r"\b(?:how|where|which channel|what (?:route|channel)|submission (?:route|channel))\b", q) and (
        re.search(SUBMIT_ACTION, q) or (
            re.search(r"\b(?:send|forward|file)\b", q) and re.search(PACKET, q)
        )
    ):
        return "submission_route"
    if re.search(r"\b(?:contact|communication) (?:preference|method)\b", q) or (
        re.search(CONTACT_ACTION, q) and re.search(r"\b(?:how|method|way|means|prefer\w*)\b", q)
    ):
        return "contact_method"
    if re.search(r"\b(?:which|what) (?:clinic|facility)\b|\bdestination\b|\bwhere\b.*\b(?:referred|referral going)\b", q):
        return "destination"
    if (re.search(r"\b(?:what|which) (?:coverage )?(?:plan|insurance)\b", q)
            and not re.search(r"\b(?:deductible|premium|cost|expired?|co-?pay|coinsurance|cover)\b", q)):
        return "plan"
    if re.search(r"^what service was requested\??$", q):
        return "requested_service"
    return None


def evidence_facts(text):
    label, separator, value = text.partition(":")
    label = " ".join(label.strip().casefold().replace("e-mail", "email").split())
    value = value.strip()
    normalized = value.casefold().rstrip(".!")
    facts = {}
    if separator and not re.search(WITHDRAWN, normalized):
        if EMAIL_LABEL.fullmatch(label) or label in ROUTE_LABELS:
            addresses = EMAIL.findall(value)
            if addresses:
                facts["email_address"] = addresses
        if label in ROUTE_LABELS and (re.search(ROUTES, normalized) or facts.get("email_address")):
            facts["submission_route"] = [value]
        if label in METHOD_LABELS and re.match(METHODS, normalized):
            facts["contact_method"] = [value]
        if label in PERMISSION_LABELS:
            if normalized in YES:
                facts["contact_permission"] = ["Yes"]
            if normalized in NO:
                facts["contact_permission"] = ["No"]
        if normalized and normalized not in {"unknown", "none", "not provided", "n/a", "pending"}:
            for field, heading in PACKET_FIELDS.items():
                if label == heading.casefold():
                    facts[field] = [value]

    statement = (value if separator and label in {"note", "intake note"} else text).casefold().rstrip(".!")
    if re.fullmatch(r"(?:the person|the applicant|they) agreed (?:that staff could get in touch|to be contacted)", statement):
        facts["contact_permission"] = ["Yes"]
    if re.fullmatch(r"(?:the person|the applicant|they) (?:declined to be contacted|said staff may not get in touch)", statement):
        facts["contact_permission"] = ["No"]
    return facts


def citation(chunk, names):
    return dict(id=chunk["id"], name=names[chunk["id"]], version=chunk["version"],
                page=chunk["page"], line=chunk["line"], text=chunk["source_text"])


def review_answer(question, chunks, ranked, names):
    fact = requested_fact(question)
    if fact is None:
        return dict(outcome="requested_fact_unverified", fact=None, answers=[],
                    related=[citation(hit, names) for hit in ranked])

    sibling = {
        "email_address": "submission_route", "submission_route": "email_address",
        "contact_permission": "contact_method", "contact_method": "contact_permission",
    }.get(fact)
    answers = {}
    related = []
    seen = set()
    # Check the whole current packet so lexical rank cannot hide a conflicting line.
    for chunk in chunks:
        key = (chunk["id"], chunk["version"], chunk["page"], chunk["line"])
        if key in seen:
            continue
        seen.add(key)
        fields = evidence_facts(chunk["source_text"])
        for value in fields.get(fact, []):
            answers.setdefault(" ".join(value.casefold().split()), dict(value=value, citation=citation(chunk, names)))
        if sibling in fields and fact not in fields and len(related) < 3:
            related.append(citation(chunk, names))

    if len(answers) > 1:
        outcome = "conflicting_evidence"
    elif answers:
        outcome = "answer_found"
    else:
        outcome = "requested_fact_unverified"
    return dict(outcome=outcome, fact=fact, answers=list(answers.values()), related=related if not answers else [])
