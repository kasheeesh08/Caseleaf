"""Identify a checklist property independently from the requested answer form."""

import re


PAPER = re.compile(r'\b(?:forms?|documents?|docs|packet|paperwork|checklist|requirements?|categories)\b')
POSSESSION = re.compile(r'\b(?:on file|on hand|in hand|available|present|possess\w*|contain\w*|hold\w*|got)\b')
RECEIPT = re.compile(r'\b(?:arriv\w*|come\s+in|receiv\w*|suppl\w*|deliver\w*|provid\w*|upload\w*|sav\w*)\b')
PENDING_RECEIPT = re.compile(
    r'\b(?:yet\s+to|still\s+to|not(?:\s+yet)?|await\w*|pending)\b[^,.!?]{0,55}'
    r'\b(?:arriv\w*|come\s+in|receiv\w*|receipt|suppl\w*|deliver\w*|provid\w*|upload\w*)\b'
)
HAVE_POSSESSION = re.compile(r'\b(?:have|has|had)\b(?!\s+(?:not|yet|still|been|to|arriv\w*|receiv\w*|'
                             r'suppl\w*|deliver\w*|provid\w*|upload\w*|come\s+in)\b)')
SHORTAGE = re.compile(r'\b(?:missing|absent|lack\w*|shortage|short of|outstanding|pending|due|left|remain\w*|'
                      r'still need\w*|need\w* to (?:collect|obtain|provide|upload)|collect\w*|obtain\w*|chase\w*)\b')
REVIEW = re.compile(r'\b(?:await\w* review|under review|pending review|need\w* (?:review|attention|verification)|'
                    r'for review|unverified|incomplete)\b')
COMPLETE = re.compile(r'\b(?:complete\w*|ready|prepared|finished|sorted|verified)\b')
ALL = re.compile(r'\b(?:all|every|each|everything|full set|the required|required|compulsory)\b')
ANY = re.compile(r'\b(?:any|anything|something|one or more)\b')
BOOLEAN = re.compile(r'^(?:please\s+)?(?:is|are|do|does|did|have|has|can|could|would|should|any|anything|got)\b')
LIST = re.compile(r'\b(?:which|what|list|show|name|identify|give|tell|separate|break down)\b')


def checklist_request(text, topic=None, task='question', named=None):
    """Return (operation, property, expression), with no fallback to a guessed polarity."""
    if task in {'form_count', 'approval', 'conflicts', 'identity', 'event_date', 'actions'}:
        return None
    text = re.sub(r"\b(has|have|had)n['’]t\b", r'\1 not', text)
    collecting = bool(re.search(r'\b(?:collect\w*|obtain\w*|chase\w*)\b', text) and
                      re.search(r'\b(?:need\w*|anything|something|what|which)\b', text))
    if not (PAPER.search(text) or topic == 'documents' or collecting):
        return None
    review = bool(REVIEW.search(text) or re.search(r'\bawait\w*\s+(?:human\s+)?review\b', text))
    pending_receipt = bool(PENDING_RECEIPT.search(text))
    missing = pending_receipt or bool(SHORTAGE.search(text)) and not (review and not re.search(
        r'\b(?:missing|absent|lack\w*|short of|collect\w*|obtain\w*)\b', text))
    complete = bool(COMPLETE.search(text))
    possession = bool(POSSESSION.search(text) or RECEIPT.search(text) and not pending_receipt
                      or HAVE_POSSESSION.search(text) and not pending_receipt)
    boolean = bool(BOOLEAN.search(text) and not LIST.search(text))
    expression = 'boolean' if boolean else 'list' if LIST.search(text) else 'neutral'
    if named and task == 'availability' and (missing or review or complete or possession):
        property_name = ('any_missing' if missing else 'any_review' if review else
                         'all_complete' if complete else 'all_on_file')
        return 'availability', property_name, expression
    if review and not missing:
        return 'missing', 'any_review', expression
    if missing:
        # Requiring a category defines the checklist universe; only a
        # shortage predicate can establish an outstanding request.
        property_name = 'any_missing' if pending_receipt or collecting or re.search(r'\b(?:missing|absent|lack\w*|shortage|short of)\b', text) else 'outstanding'
        return 'missing', property_name, expression
    if complete:
        return 'completeness', 'all_complete', expression
    if possession:
        property_name = 'any_on_file' if ANY.search(text) and not ALL.search(text) else 'all_on_file'
        return 'inventory', property_name, expression
    return None
