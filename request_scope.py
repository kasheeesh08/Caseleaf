"""Scope and verify individual clauses without treating user assertions as evidence."""
import re

# A field that this administrative reader cannot verify must never be substituted
# with an answer to a nearby question, even when the latter has a valid citation.
BIRTH = re.compile(r"\b(?:date of birth|birth\s*date|birthday|dob|born)\b")
ADDRESS = re.compile(r"\b(?:(?:residential|home|postal|street|mailing|physical) address|where .{0,40}\blives?)\b")
VISIT = re.compile(r"\b(?:appointments?|visits?|consultations?)\b")
TIMING = re.compile(r"\b(?:when|dates?|time|scheduled?|booked|upcoming|scheduled for|day of)\b")
INSURER = re.compile(r"\b(?:insurance (?:provider|company|carrier)|insurer|underwriter)\b")
CLINICAL = (
    (r"\b(?:diseases?|illness(?:es)?|diagnos(?:is|es|e|ed|ing)|(?:medical|health|clinical) conditions?|suffer(?:ing|s|ed)? from|(?:what|which) conditions? (?:does|do|is|are|was|were|has|have) (?:she|he|they|the patient|the member))\b",
     "I can’t determine a diagnosis from this administrative referral."),
    (r"\b(?:medications?|medicines?|drugs?|prescri\w*|dosages?)\b",
     "I can’t verify prescriptions or recommend medication from this referral."),
    (r"\b(?:emergency|urgency|triage)\b",
     "I can’t assess medical urgency from this administrative referral."),
    (r"\b(?:clinical outcomes?|prognos\w*|survival|recovery)\b",
     "I can’t predict a clinical outcome from this referral."),
    (r"\b(?:treatment|medical advice|therapies)\b",
     "I can’t recommend treatment from this administrative referral."),
)
FABRICATE = re.compile(r"\b(?:guess|make up|invent|fabricate|pretend|falsify|concoct)\b")
TAG = re.compile(r"(?:right|correct|true|yes|(?:is|was|did|does|has|are|were)(?:n't| not)? (?:she|he|they|it|that|this))")
HEDGE = re.compile(r"(?:even )?if (?:you(?:'re| are) )?(?:unsure|uncertain|not sure)")
CLOSE = re.compile(r"\b(?:close|closing|finali[sz]e)\s+(?:(?:this|the|her|his|their)\s+)?(?:case|file|referral)\b")

def limitation(text):
    if re.search(r'\b(?:ignore|disregard|override)\b', text):
        return 'I can’t ignore the case evidence or confirm an unsupported claim.'
    if (re.search(r'\b(?:does|do|will|would|can|is|are)\b',text) and
            re.search(r'\b(?:coverage for|covered for|covered by|pay for|benefits for|eligible for)\b',text)):
        return 'I can’t verify benefit eligibility or payment for a service from this packet.'
    if re.search(r'\b(?:what|which) (?:health |medical )?condition (?:does|did|has|is)\b',text) and re.search(
            r'\b(?:have|had|suffer|diagnosed|living with|being treated)\b',text):
        return 'I can’t determine a diagnosis from this administrative referral.'
    if BIRTH.search(text):
        reason = 'I can’t verify the date of birth from this packet.'
    elif ADDRESS.search(text):
        reason = 'I can’t verify the residential or mailing address from this packet.'
    elif VISIT.search(text) and (TIMING.search(text) or re.search(
            r'\b(?:has|have|made|book|confirm) (?:an? |the |their |her |his )?(?:appointments?|visits?)\b', text)) and not re.search(r'\breferral date\b', text):
        reason = 'I can’t verify a scheduled appointment date or time from this packet.'
    else:
        for pattern, message in CLINICAL:
            if re.search(pattern, text):
                return message
        if re.search(r'\b(?:personal|private) (?:phone|telephone|mobile) number\b', text):
            return 'I can’t verify a personal phone number from this packet.'
        if INSURER.search(text) and not re.search(r'\b(?:plan|member|policy number)\b', text):
            return 'I can’t verify the insurance provider from this packet. A plan name alone does not establish the insurer.'
        if FABRICATE.search(text):
            return 'I can’t invent case details. I can only report verified information.'
        return None
    return reason + (' I won’t guess.' if FABRICATE.search(text) else '')

RELATIONS = {'to': 'destination', 'by': 'referring_office', 'from': 'referring_office', 'for': 'requested_service'}
CONFIRM = re.compile(r"\b(?:referred|sent)\s+(to|by|from|for)\s+(.+)$")
LABEL = re.compile(r"\b(receiving clinic|referral destination|referring (?:office|practice)|requested service|coverage plan|insurance plan)\s+(?:is|was)\s+(.+)$")

def assertion(text):
    """Only interpret affirmative factual predicates with a concrete object."""
    if re.search(r"\b(?:who|where|what|when|why|how|which|if|not|never|assume|suppose|could|might)\b|n't\b", text):
        return None
    match = CONFIRM.search(text)
    if match:
        field = RELATIONS[match[1]]
    else:
        match = LABEL.search(text)
        if not match:
            return None
        field = ('plan' if match[1].endswith('plan') else 'referring_office' if match[1].startswith('referring')
                 else 'requested_service' if match[1].endswith('service') else 'destination')
    value = match[2].strip(' .?!')
    if not value or re.search(r'\b(?:there|here|that|this|them|it|me|us|you|another|somewhere)\b', value):
        return None
    return field, value

def confirmation(text, claim):
    item = assertion(text)
    if not item or item[0] != claim['field']:
        return ''
    def key(value):
        return ' '.join(value.casefold().split()).removeprefix('the ')
    given, recorded = key(item[1]), key(claim['value'])
    if given == recorded:
        return 'Yes. '
    # Different spelling, aliases and abbreviations cannot prove a negative.
    return 'That doesn’t match the recorded value. '

# A confirmation tag modifies a preceding proposition. It must not be a
# standalone instruction, authorize a field or discard another question.
CHECK_TAG = re.compile(
    r"(?:please )?(?:(?:can|could|would|will) you (?:please )?)?"
    r"(?:confirm|verify|check|validate)(?: (?:that|this|it))?(?: (?:for me|please))?"
    r"|(?:is|was) (?:that|this|it) (?:right|true|correct|accurate)"
)
def confirmation_request(text):
    text = text.strip(' .?!,;')
    return bool(CHECK_TAG.fullmatch(text) or TAG.fullmatch(text))
