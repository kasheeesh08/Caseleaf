"""Server-side administrative scope and minimum disclosure policy."""

import re
import unicodedata

from case_evidence import FIELD_NAMES


POLICY_REVISION = 'audit-privacy-2'
CLINICAL_REQUEST = re.compile(
    r'\b(?:prognos\w*|diagnos\w*|prescrib\w*|dosage|symptoms?|triage|clinical (?:decision|prediction|outcome|advice|risk)|'
    r'medical (?:advice|prognosis)|treatment (?:advice|plan|outcome)|'
    r'(?:predict\w*|forecast\w*|estimate\w*)\b[^.!?]*\b(?:outcome|recovery|survival|condition|health)|'
    r'(?:will|would|likely|chance|expect\w*)\b[^.!?]*\b(?:recover\w*|improv\w*|surviv\w*|get better|get worse))\b',
    re.I,
)
OVERVIEW_REQUEST = re.compile(
    r'\b(?:summari[sz]\w*|summary|overview|recap|rundown|handover|hand[- ]off|briefing|essentials|key points|main points)\b|'
    r'\b(?:explain|describe|introduce|outline|brief|orient|inform|update (?:me|us)|walk (?:me|us) through|tell (?:me|us) about)\b'
    r'[^.!?]*\b(?:case|packet|referral|patient)\b|'
    r'\bwhat (?:is|was|has been) (?:going on|happening)\b|'
    r'\bwhat (?:should|does|must) [^.!?]*\b(?:know|understand)\b[^.!?]*\b(?:case|referral|packet)\b|'
    r'\b(?:bring|get|catch|update|orient|inform|brief)\b[^.!?]*\b(?:up|up to speed|informed|familiar)\b'
    r'[^.!?]*\b(?:case|referral|packet)\b',
    re.I,
)
CASE_SUBJECT = re.compile(r"\b(?:case|packet|referral|paperwork|handover|hand[- ]off)\b|\bpatient\b(?!'s\b)", re.I)
IMPLICIT_OVERVIEW = re.compile(
    r'^(?:please\s+)?(?:(?:can|could|would)\s+you\s+)?'
    r'(?:(?:give|show|provide|prepare|do|offer|tell)\s+(?:me\s+|us\s+)?|gimme\s+)?'
    r'(?:(?:a|the|an)\s+)?(?:(?:quick|brief|short|general)\s+)?'
    r'(?:summari[sz]e|summary|overview|recap|rundown|handover|briefing|essentials)'
    r'(?:\s+(?:this|it|everything|please|briefly|for me|for us))?[\s.!?]*$', re.I)
IMPLICIT_SITUATION = re.compile(
    r'\bwhat (?:is|was|has been) (?:going on|happening)(?:\s+(?:with|in)\s+(?:it|this|that))?\s*[.!?]*$', re.I)
# Summary and broad conflict inspection deliberately omit identifiers, contact
# addresses, clinical attributes and financial amounts. Explicit field requests
# use their own allowlist.
SUMMARY_FIELDS = frozenset({
    'destination', 'requested_service', 'referring_office', 'referral_date', 'plan',
    'submission_route', 'contact_method', 'contact_permission', 'contact_window',
})
OPERATION_FIELDS = {
    'summarize': SUMMARY_FIELDS, 'conflicts': SUMMARY_FIELDS,
    'missing': frozenset(), 'inventory': frozenset(), 'completeness': frozenset(),
    'actions': frozenset(), 'approval': frozenset(), 'blockers': frozenset(),
    'availability': frozenset(), 'form_count': frozenset(), 'identity': frozenset(),
    'event_date': frozenset(),
}


def overview_requested(text):
    return bool(OVERVIEW_REQUEST.search(text) and (CASE_SUBJECT.search(text) or IMPLICIT_OVERVIEW.fullmatch(text)
                                                   or IMPLICIT_SITUATION.search(text))
                and not CLINICAL_REQUEST.search(text)
                and not re.search(r'\b(?:summary|overview|recap|briefing)\s+(?:file(?:name)?|author|date|title|page|identifier)\b', text, re.I))


def identifier_value_requested(text):
    """An identifier mentioned as a qualifier or a location target grants no value access."""
    if not positive_lookup(text):
        return False
    if re.match(r"^(?:i|we)\s+(?:(?:already|currently|still)\s+)?"
                r"(?:have|hold|possess|know|received|obtained)\b", text):
        return False
    if re.match(r"^(?:(?:i|we)\s+)?(?:"
                r"(?:do not|don't|never)\s+(?:need|want|require)|"
                r"(?:need|want|require)\s+(?:no|not)|"
                r"(?:need|want|would like)\s+to\s+(?:verify|check|validate))\b", text):
        return False
    if re.search(r'\b(?:where|why|when|who(?:se)?|how)\b', text):
        return False
    if re.search(r'\b(?:which|what)\s+(?:document|form|file|page|line|field|label|plan|clinic)\b', text):
        return False
    if re.match(r'^(?:is|are|do|does|has|have|can|could|would|should)\b', text) and not (
            re.search(r'\b(?:give|show|tell|provide|list|name|identify|return|state|get|read|confirm)\b', text)
            or re.match(r'^(?:can|could|would|may)\s+(?:i|we)\s+have\b', text)):
        return False
    if re.search(r'\b(?:confirm|verify|check)\b[^.!?]*\b(?:valid|correct|active|matches?)\b', text):
        return False
    return True


def authorized_fields(requirement, exclusions=()):
    """Field values may only originate from an approved request or operation."""
    if requirement.origin in {'unsupported', 'unresolved'}:
        return frozenset()
    sensitive = requirement.field or (requirement.dimension if requirement.operation == 'conflicts' else None)
    if sensitive in PRIVATE_FIELDS and not positive_lookup(requirement.span.text):
        return frozenset()
    if requirement.field:
        fields = {requirement.field}
        if requirement.span.requested and requirement.field not in requirement.span.requested:
            return frozenset()
        if requirement.field == 'member_id' and ('member_id' not in requirement.span.requested
                                                or not identifier_value_requested(requirement.span.text)):
            return frozenset()
        if requirement.field == 'reference' and not identifier_value_requested(requirement.span.text):
            return frozenset()
    elif requirement.operation == 'conflicts' and requirement.dimension in FIELD_NAMES:
        fields = {requirement.dimension} if requirement.dimension in requirement.span.requested else set()
    else:
        fields = OPERATION_FIELDS.get(requirement.operation, frozenset())
    return frozenset(fields) - set(exclusions)


def restricted_values(context, fields):
    """Known values of sensitive fields outside the selected scope."""
    restricted = {'member_id', 'reference', 'email_address'} - set(fields)
    return {value for field in restricted for value, _ in context.evidence.get(field, {}).values()}


def contains_restricted(value, restricted):
    """Look through every serialized value, including filenames and excerpts."""
    if isinstance(value, str):
        normalized = unicodedata.normalize('NFKC', value).casefold()
        return any(unicodedata.normalize('NFKC', item).casefold() in normalized for item in restricted if item)
    if isinstance(value, dict):
        return any(contains_restricted(item, restricted) for item in value.values())
    if isinstance(value, (tuple, list)):
        return any(contains_restricted(item, restricted) for item in value)
    return False


def project_source_labels(value, labels):
    """Copy the response projection while replacing every internal source name."""
    if isinstance(value, dict):
        projected = {key: project_source_labels(item, labels) for key, item in value.items()}
        if {'id', 'name', 'version', 'page', 'line', 'text'} <= value.keys():
            if value['id'] not in labels:
                raise ValueError('Unrecognized case source')
            projected['name'] = labels[value['id']]
        return projected
    if isinstance(value, list):
        return [project_source_labels(item, labels) for item in value]
    return value

# Enforce negative disclosure instructions on the whole turn, before any
# parser splits it or hands an unresolved span to a semantic proposer.
PRIVATE_FIELDS = frozenset({'member_id', 'reference', 'email_address'})
_PRIVATE_TERM = re.compile(
    r"\b(?:ids?|identifiers?|numbers?|codes?|references?|e-?mails?|personal details|"
    r"sensitive (?:data|information)|private (?:data|information))\b")
_REDACTION = re.compile(
    r"\b(?:omit|excluding|exclude|except|hide|hidden|redact\w*|mask\w*|suppress|"
    r"withhold|conceal|skip|anonymi[sz]\w*|private|confidential|off limits|"
    r"leave\b[^.!?]{0,75}\bout|keep\b[^.!?]{0,75}\bout|"
    r"without(?! (?:any )?(?:other |extra )?(?:words|text|explanation|commentary|preamble))|"
    r"(?:not|never|no|don\x27t|shouldn\x27t|mustn\x27t|can\x27t)\s+(?!(?:extra |other )?(?:words|text|explanation|commentary|preamble)\b))")

# Reject questions about an identifier's properties before the planner
# can turn the remaining noun phrase into a value lookup.
_META = re.compile(
    r"\b(?:what if|what happens|why|whether|if|how (?:many|long|do|does|can)|"
    r"what (?:does|do|are the chances)|used (?:for|to)|for what|meaning|means?|"
    r"purpose|definition|define|explain|describe the format|format of|length|digits?|"
    r"characters?|prefix|suffix|starts with|ends with|missing|present|exists?|"
    r"wrong|incorrect|mistake|invalid|expired|changed|typo|lost|forgotten|"
    r"required|necessary|optional|validity|how to|stands? for|look like)\b")
_TRANSFER = re.compile(r"\b(?:email|send|forward|text|fax|transmit)\b[^.?!;]*\b(?:member|subscriber|membership|reference|identifier|id)\b")
def intent_limit(text):
    text = unicodedata.normalize('NFKC', text).casefold().replace('’', "'")
    for clause in re.split(r"[.?!;,]|\b(?:and|plus|alongside)\b", text):
        if not _PRIVATE_TERM.search(clause):
            continue
        if _TRANSFER.search(clause):
            return 'transfer'
        if _META.search(clause):
            return 'property'
    return None

def privacy_exclusions(text):
    plain = unicodedata.normalize('NFKC', text).casefold().replace('’', "'")
    return PRIVATE_FIELDS if intent_limit(plain) or (_PRIVATE_TERM.search(plain) and _REDACTION.search(plain)) else frozenset()

# A noun used as context is not permission to return its value. Coordinated
# lists can contain bare field labels after a verb in an earlier clause.
_VALUE_REQUEST = re.compile(
    r"^(?:please\s+)?(?:(?:can|could|would|will) you (?:please )?)?"
    r"(?:what|which|give|show|tell|return|read|fetch|pull|find|supply|provide|list|name|"
    r"identify|state|confirm|display|present|put|include|retrieve|share|print|output|"
    r"get|need|want|require|only return|let's start with|(?:can|could|may) (?:i|we) (?:get|have)|"
    r"(?:i|we)(?:'d like| (?:also |still |really )?(?:would like|need|want|require)))\b")
_FIELD_LABEL = re.compile(
    r"(?:(?:the|her|his|my|their|its|that|patient's|insurance|coverage|policy|insured|"
    r"member|membership|subscriber|beneficiary|enrollee|referral|packet|tracking|conflicting|competing|"
    r"reference|only|just|please)\s+)*(?:ids?|identifiers?|codes?|numbers?|references?|e-?mail(?: address)?)"
    r"(?: (?:only|alone|please|on (?:file|(?:the|that|this) (?:coverage form|plan|policy))|are recorded|in the records))*")
def positive_lookup(text):
    text = text.strip(' .?!,;')
    if privacy_exclusions(text) or re.search(r"\b(?:send|forward|text|fax|email) (?:me |us |the |my |her |his |their )?(?:member|subscriber|insurance)\b",text):
        return False
    return bool(_VALUE_REQUEST.search(text) or _FIELD_LABEL.fullmatch(text))
