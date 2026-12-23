"""Request-side relationships and presentation directives for the read-only assistant."""

import re

from query_plan import Presentation
from assistant_policy import identifier_value_requested


SOURCE = re.compile(r'\b(?:source|origin\w*|sender|sending|referr(?:er|ing)|initiator)\b')
DESTINATION = re.compile(r'\b(?:destination|recipient|receiver|receiv\w*|incoming)\b')
PARTY = re.compile(r'\b(?:office|practice|clinic|facility|provider|organisation|organization|team|person)\b')
COVERAGE = re.compile(r'\b(?:insur\w*|coverage|policy|benefits?|payer)\b')
IDENTIFIER = re.compile(r'\b(?:ids?|identif\w*|numbers?|codes?)\b')
MEMBERSHIP = re.compile(r'\b(?:members?(?:hip)?|beneficiar\w*|subscriber|enrol\w*|insured)\b')
SERVICE = re.compile(r'\b(?:service|visit|appointment|consultation)\b')
RECORD_DATE = re.compile(r'\b(?:date|dated|day|when)\b')
PAPERWORK = re.compile(r'\b(?:forms?|documents?|docs|packet|checklist|paperwork|requirements?)\b')
ACTION = re.compile(r'\b(?:next (?:administrative )?(?:steps?|actions?|tasks?)|(?:must|should|need\w* to|have to|gotta)\s+(?:(?:we|i|staff|they|the \w+)\s+)?(?:do|take|perform|handle)\b|\bwhat\s+(?:is\s+)?(?:left|remains|needs)\s+to\s+be\s+done\b)')
HANDOVER = re.compile(r'\b(?:handover|hand[- ]off|summary|overview|briefing|rundown|recap)\b|\bbrief\s+(?:me|(?:my|the)\s+\w+)\s+(?:on|about)\b')
RESET = re.compile(r'\b(?:clear|reset|forget|drop) (?:the |this |that |previous )*(?:topic|context|conversation)\b')
TOPIC_LEAD = re.compile(r'^(?:(?:now\s+)?(?:(?:going|returning)\s+back|back|switch(?:ing)?|turn(?:ing)?|mov(?:e|ing)|return(?:ing)?)\s+to|as for|regarding|speaking of)\s+([^,:;.?!]+)(?:[:,;.!]\s*|$)')
# A positive demand with a noun-phrase object carries a request of its own.
# Infinitives describing a goal and subordinate conditions are different.
VALUE_DEMAND = re.compile(r'^(?:(?:i|we)\s+(?:(?:also|still|really)\s+)?)?'
                          r'(?:need|want|require|would like)\s+'
                          r'(?!to\b|that\b|if\b|whether\b|no\b|not\b)(?:both\s+)?(?=\S)')

# These matches describe the requested head. A later modifier can name a different entity without requesting it.
QUALIFIER = re.compile(r'\b(?:under|according to|associated with|corresponds? to|sent by|requested by|filed by|recorded by|from within)\b')
TIME_RELATION = re.compile(r'\b(?:date|time)\s+(?:of|for|on)\b')
SENDER_RELATION = re.compile(r'\b(?:sent|send(?:s|ing)?|originat\w*|initiat\w*|made|issued|referred|request(?:ed|s|ing))\b')
RECEIVER_RELATION = re.compile(r'\b(?:receiv\w*|accept\w*|taking)\b')
SOURCE_DIRECTION = re.compile(r'\bfrom\b|\boriginat\w*\b|\btrace\w*\s+back\b')
FIELD_HEADS = {
    'member_id': re.compile(r'\b(?:member|membership|beneficiary|subscriber|insured|enrollee)\s+(?:ids?|identifiers?|numbers?|codes?)\b'),
    'plan': re.compile(r'\b(?:plan|insurer)\b'),
    'referral_date': re.compile(r'\b(?:referral date|date)\b'),
    'requested_service': SERVICE,
    'referring_office': re.compile(r'\b(?:source of (?:the )?referral|origin\w*|sender|initiator|'
                                   r'sending (?:office|practice|provider|clinic|facility|organi[sz]ation)|'
                                   r'referr(?:er|ing)(?:\s+(?:office|practice|provider|organi[sz]ation))?)\b'),
    'destination': DESTINATION,
}
NUMBER_WORDS = {'a': 1, 'one': 1, 'single': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5}
COUNTS = re.compile(r'\b(?:(?:in|using|exactly|limit(?:ed)? to|at most|no more than)\s+)?'
                    r'(?:(?:an?|exactly)\s+)?(\d+|one|single|two|three|four|five)[ -]+'
                    r'(words?|sentences?)(?:\s+(?:answer|reply|response))?\b')
BARE_SUFFIX = re.compile(
    r'\b(?:and\s+)?nothing (?:else|more)\b|\b(?:by itself|on its own)\b|'
    r'\b(?:no|without) (?:any )?(?:(?:other|extra)\s+)?(?:words|text|explanation|commentary|preamble)\b|'
    r'\bas (?:a|the|one) (?:name|value)(?=\s*(?:and\s+nothing|[.!?;,]|$))'
)
BARE = re.compile(r'\b(?:only|just) (?:the )?(?:answer|value|name|number)\b|\b(?:name|value|answer|number|identifier|id) (?:only|alone)\b')
ONLY_FOCUS = re.compile(r'^(?:(?:please\s+)?(?:give|show|tell|send|print|output|return|state)\s+(?:me\s+|us\s+)?)?'
                        r'(?:only|just)\s+(?:the\s+)?([^,;.!?]+)')
FORMATS = {
    'table': re.compile(r'\b(?:as|in|using|into|make|create|prepare) (?:a )?(?:(?:two|2)[ -]column )?(?:table|columns)\b|\b(?:compare|contrast|side by side)\b'),
    'bullets': re.compile(r'\b(?:in |as )?(?:bullets?|bullet points?|bullet list|as a list|list format)\b'),
    'groups': re.compile(r'\b(?:separately|in separate groups?|group(?:ed)? by)\b'),
    'brief': re.compile(r'\b(?:briefly|concise|short answer|simple language|quick overview)\b'),
    'detailed': re.compile(r'\b(?:in detail|detailed|with details)\b'),
}
EXCLUSION = re.compile(r'\b(?:exclude|omit|leave out|without|do not include|not)\s+(?:the\s+)?'
                       r'(member (?:id|identifier|number)|insurance plan|coverage plan|referral date|'
                       r'referring (?:office|practice|organi[sz]ation)|destination|requested service|'
                       r'clin(?:ic|ical) (?:name|reason)|patient name|sender|receiver|recipient|origin)\b')


def focus(text):
    boundary = QUALIFIER.search(text)
    return text[:boundary.start()].strip() if boundary and boundary.start() else text


def relationship_fields(text, topic=None):
    """Resolve a requested head and its argument role before considering modifiers."""
    demand = VALUE_DEMAND.match(text)
    head = focus(text[demand.end():] if demand else text)
    actor = re.search(r'\bwho(?:se)?\b|\b(?:which|what|name|identify)\s+(?:the\s+)?(?:office|practice|provider|person)\b|'
                      r'^(?:the\s+)?(?:office|practice|provider|person)\s+(?:that|which|they|she|he|it|the patient)\b', head)
    place = re.search(r'\b(?:where|(?:which|what)\s+(?:receiving\s+)?(?:clinic|facility|location|place|site)|'
                      r'(?:name|label) of (?:the )?(?:clinic|facility|location|place|site))\b', head)
    place_head = re.match(r'^(?:(?:please\s+)?(?:give|show|list|name|identify|state|return)\s+(?:me\s+)?)?(?:the\s+)?'
                          r'(?:clinic|facility|location|site)(?:\s+name)?$', head)
    transfer = re.search(r'\b(?:sent|referred|headed|directed|going)\b[^.!?]*\bto\s*$', head)
    directed = (topic == 'referral' or topic != 'documents' and topic_evidence(head) == 'referral'
                or bool(actor and (SOURCE_DIRECTION.search(head) or SENDER_RELATION.search(head) or RECEIVER_RELATION.search(head)))
                or bool(place and transfer) or bool(place_head))
    if directed:
        if re.search(r'\b(?:when|(?:which|what) (?:day|date)|(?:the )?date of)\b', head) and not re.search(r'\b(?:appointment|visit|consultation) (?:is|was) scheduled\b', head):
            return ('referral_date',)
        if re.search(r'\b(?:what|which)\b[^.!?]*\b(?:referred|seen|going|sent)\b[^.!?]*(?:\bfor|\bto receive)\s*$', head):
            return ('requested_service',)
        if actor and RECEIVER_RELATION.search(head) and not SENDER_RELATION.search(head):
            return ('destination',)
        if actor and (SENDER_RELATION.search(head) or SOURCE_DIRECTION.search(head) or SOURCE.search(head)):
            return ('referring_office',)
        if place and SOURCE_DIRECTION.search(head):
            return ('referring_office',)
        if (place or place_head) and not re.search(r'\b(?:submit\w*|fil\w*)\b', head):
            return ('destination',)
    # The first explicit head in the question's noun phrase is the requested
    # argument. A predicate or prepositional modifier may mention another field.
    candidates = []
    for field, pattern in FIELD_HEADS.items():
        if match := pattern.search(head):
            if field == 'referral_date' and not directed:
                continue
            if field == 'referring_office' and match[0] == 'referring' and not PARTY.search(head):
                continue
            if field == 'destination' and not directed and not re.search(r'\b(?:destination|recipient|receiver)\b', head):
                continue
            if field == 'plan' and re.search(r'\bdeductible\b', head):
                continue
            candidates.append((match.start(), field))
    if identifier := IDENTIFIER.search(head):
        contextual_number = topic == 'coverage' and (
            re.search(r'\b(?:its|that|the|same) (?:id|number|identifier)\b', head)
            or re.search(r'\b(?:their|her|his) (?:id|number|identifier)\b', head) and re.search(r'\b(?:plan|policy)\b', head))
        coverage_identifier = COVERAGE.search(head) and identifier[0] not in {'code', 'codes'}
        if (MEMBERSHIP.search(head) or coverage_identifier or contextual_number) and not any(
                field == 'member_id' for _, field in candidates):
            candidates.append((identifier.start(), 'member_id'))
    elif MEMBERSHIP.search(head) and re.search(r'\b(?:which|what)\s+(?:value|code|number)\b', head) and re.search(
            r'\b(?:distinguish\w*|identif\w*|unique\w*)\b', head):
        candidates.append((0, 'member_id'))
    if not identifier_value_requested(text):
        candidates = [(position, field) for position, field in candidates if field != 'member_id']
    if candidates:
        candidates.sort()
        first, field = candidates[0]
        # A bare role noun is a request; in a clause it can also be the
        # subject performing a service request.
        if field == 'referring_office' and re.search(r'\bwhat\b.*\b(?:request\w*|order\w*)\b', head) and not actor:
            if not PAPERWORK.search(head):
                return ('requested_service',)
        return (field,)
    if directed and re.search(r'\bwhat\b.*\b(?:request\w*|order\w*)\b', head) and not PAPERWORK.search(head):
        return ('requested_service',)
    return ()


def topic_evidence(text):
    head = focus(text)
    if PAPERWORK.search(head):
        return 'documents'
    if re.search(r'\b(?:approv\w*|workflow|case agent|rejected|sign[- ]off)\b', head):
        return 'workflow'
    if COVERAGE.search(head) or MEMBERSHIP.search(head) and IDENTIFIER.search(head):
        return 'coverage'
    if (SOURCE.search(head) or DESTINATION.search(head) or SERVICE.search(head)
            or re.search(r'\b(?:referral|referred|clinic|facility)\b', head)):
        return 'referral'
    if re.search(r'\b(?:contact|consent|phone|email|call)\b', head):
        return 'contact'
    return None


def directives(text, previous=None):
    """Return presentation and a same-length request with directives blanked out."""
    spans = []
    excluded = []
    for match in EXCLUSION.finditer(text):
        target = match.group(1)
        excluded.extend(relationship_fields(target, 'coverage' if target.startswith('member ') else 'referral'))
        if 'member ' in target:
            excluded.append('member_id')
        spans.append(match.span())
    style, limit, invalid = 'default', None, None
    if match := COUNTS.search(text):
        style = 'words' if match[2].startswith('word') else 'sentences'
        limit = int(match[1]) if match[1].isdigit() else NUMBER_WORDS[match[1]]
        if not 1 <= limit <= (100 if style == 'words' else 8):
            invalid = f'The requested {style[:-1]} limit is outside the supported range.'
            limit = None
        spans.append(match.span())
    only = ONLY_FOCUS.match(text)
    bare_field = only and relationship_fields(only[1], topic_evidence(only[1]))
    if (BARE.search(text) or BARE_SUFFIX.search(text) or bare_field or (only and PAPERWORK.search(only[1]) and re.search(r'\bname\b', only[1]))) and limit is None and invalid is None:
        style = 'bare'
    spans.extend(match.span() for match in BARE_SUFFIX.finditer(text))
    spans.extend(match.span() for match in re.finditer(r'\bin that order\b', text))
    spans.extend(match.span() for match in re.finditer(
        r'(?<=[,.!?;])\s*(?:only|just)\s+(?:the\s+)?(?:answer|value|name|number)(?=[,.!?;]|$)', text))
    for name, pattern in FORMATS.items():
        if match := pattern.search(text):
            if style == 'default':
                style = name
            # A comparison verb can also establish a directional contrast, so leave it in the request.
            if not match[0].startswith(('compare', 'contrast', 'quick overview')):
                spans.append(match.span())
    if match := re.search(r'\b(?:same format|format it the same way)\b', text):
        spans.append(match.span())
        if previous and style == 'default':
            style, limit = previous.presentation.style, previous.presentation.limit
    chars = list(text)
    for start, end in spans:
        chars[start:end] = ' ' * (end - start)
    return Presentation(style=style, limit=limit, exclusions=tuple(dict.fromkeys(excluded)), limit_notice=invalid), ''.join(chars)
