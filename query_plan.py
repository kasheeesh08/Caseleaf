"""Typed, read-only assistant plans and their independently validated request spans."""

from enum import Enum
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from case_evidence import FIELD_NAMES
from assistant_policy import CLINICAL_REQUEST, overview_requested
from checklist_intent import checklist_request


Fact = Literal['destination', 'requested_service', 'referring_office', 'referral_date', 'plan',
               'member_id', 'reference', 'submission_route', 'email_address', 'contact_method',
               'contact_permission', 'contact_window', 'deductible', 'blood_group']
Operation = Literal['summarize', 'missing', 'conflicts', 'actions', 'completeness', 'approval', 'inventory',
                    'blockers', 'availability', 'form_count', 'identity', 'event_date']
Topic = Literal['referral', 'coverage', 'contact', 'documents', 'workflow', 'case']
Disposition = Literal['verified', 'unavailable', 'conflicting', 'unsupported', 'unresolved']

DESCRIPTIONS = {
    'summarize': 'overview of this case', 'missing': 'missing or incomplete paperwork',
    'conflicts': 'inconsistent case evidence', 'actions': 'next administrative step',
    'completeness': 'whether the packet is ready', 'approval': 'human approval status',
    'inventory': 'documents on file', 'blockers': 'barriers to finishing this case',
    'availability': 'status of one named form category', 'form_count': 'number of forms by status',
    'identity': 'selected case name or identifier', 'event_date': 'date of the referenced event',
}
FACT_TOPICS = {
    'referral': {'destination', 'requested_service', 'referring_office', 'referral_date', 'reference', 'submission_route'},
    'coverage': {'plan', 'member_id', 'deductible'},
    'contact': {'email_address', 'contact_method', 'contact_permission', 'contact_window'},
}
EVENT_TOPICS = {'referral', 'documents', 'workflow'}
DOC_OPERATIONS = {'missing', 'inventory', 'completeness', 'availability', 'form_count', 'blockers'}
MAX_REQUIREMENTS = 8


class Route(str, Enum):
    DIRECT_COMPLETE = 'direct_complete'
    NEEDS_SEMANTIC_PLANNING = 'needs_semantic_planning'
    PARTIALLY_RESOLVED = 'partially_resolved'
    NEEDS_CLARIFICATION = 'needs_clarification'
    UNSUPPORTED = 'unsupported'
    MODEL_UNAVAILABLE = 'model_unavailable'


class Presentation(BaseModel):
    style: Literal['default', 'brief', 'detailed', 'bare', 'bullets', 'table', 'groups', 'sentences', 'words'] = 'default'
    limit: int | None = Field(default=None, ge=1, le=300)
    exclusions: tuple[Fact, ...] = ()
    limit_notice: str | None = None


class Span(BaseModel):
    index: int
    start: int
    end: int
    text: str
    role: Literal['open', 'person', 'time', 'location', 'reason', 'count'] = 'open'
    topic: Topic | None = None
    contextual: bool = False
    requested: tuple[Fact, ...] = ()
    referent: Topic | None = None


class Requirement(BaseModel):
    span: Span
    field: Fact | None = None
    operation: Operation | None = None
    dimension: str | None = None
    checklist_property: str | None = None
    checklist_form: Literal['boolean', 'list', 'neutral'] | None = None
    origin: Literal['direct', 'semantic', 'unsupported', 'unresolved'] = 'direct'

    def execution(self):
        if self.field:
            return 'question', [self.field]
        if self.operation:
            return self.operation, [self.dimension] if self.dimension else []
        return 'question', []


class Outcome(BaseModel):
    requirement: Requirement
    disposition: Disposition
    message: str


class QueryPlan(BaseModel):
    normalized: str
    requirements: list[Requirement]
    presentation: Presentation
    clarification: str | None = None
    too_many: bool = False
    reset_context: bool = False
    focus_topic: Topic | None = None


class Anchor(BaseModel):
    topic: Topic
    fields: tuple[Fact, ...] = ()
    operations: tuple[Operation, ...] = ()
    entity: Literal['selected_case'] = 'selected_case'


class Turn(BaseModel):
    anchors: tuple[Anchor, ...] = ()
    event_candidates: tuple[Topic, ...] = ()
    focus_topic: Topic | None = None
    pending: Literal['event'] | None = None
    presentation: Presentation = Field(default_factory=Presentation)

    @property
    def latest(self):
        return self.anchors[0] if self.anchors else None


class Proposal(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    span: int = Field(ge=0, le=150)
    concept: Fact | Operation


class SemanticDraft(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    items: list[Proposal] = Field(max_length=MAX_REQUIREMENTS)


def topic_for(requirement):
    if requirement.operation == 'approval':
        return 'workflow'
    if requirement.operation == 'event_date' and requirement.dimension in EVENT_TOPICS:
        return requirement.dimension
    if requirement.operation in DOC_OPERATIONS:
        return 'documents'
    return next((topic for topic, fields in FACT_TOPICS.items() if requirement.field in fields),
                requirement.span.topic if requirement.operation == 'event_date' else 'case')


def unique_requirements(items):
    """Merge repeated requests in the final execution plan, retaining their first position."""
    seen = set()
    unique = []
    for item in items:
        referent = topic_for(item) if item.field or item.operation else item.span.referent or item.span.topic
        key = (item.field, item.operation, item.dimension, item.checklist_property, item.checklist_form, referent,
               item.span.index if item.origin in {'unresolved', 'unsupported'} else None)
        if key not in seen:
            unique.append(item)
            seen.add(key)
    return unique


ROLE_CONCEPTS = {
    'person': {'referring_office', 'identity'}, 'time': {'referral_date', 'event_date', 'contact_window'},
    'location': {'destination', 'submission_route', 'email_address'},
    'reason': {'requested_service', 'blockers', 'conflicts'}, 'count': {'form_count'},
}
PARAMETERIZED = {'availability', 'form_count', 'identity', 'event_date'}


def reconcile(plan, draft):
    """Check each proposal against independently derived request roles and scope."""
    unresolved = {item.span.index: item.span for item in plan.requirements if item.origin == 'unresolved'}
    decisions, candidates, accepted = [], {}, {}
    for item in draft.items:
        concept, span = item.concept, unresolved.get(item.span)
        reason = proposal_reason(concept, span, plan.presentation)
        decision = {**item.model_dump(), 'reason': reason}
        decisions.append(decision)
        if reason is None:
            candidates.setdefault(item.span, []).append(decision)
    for index, choices in candidates.items():
        concepts = {item['concept'] for item in choices}
        if len(concepts) > 1:
            for item in choices:
                item['reason'] = 'ambiguous_proposals'
            continue
        choices[0]['reason'] = 'accepted'
        for duplicate in choices[1:]:
            duplicate['reason'] = 'duplicate_proposal'
        concept = choices[0]['concept']
        checklist = checklist_request(unresolved[index].text, unresolved[index].topic)
        property_name, expression = checklist[1:] if checklist and checklist[0] == concept else (None, None)
        accepted[index] = Requirement(span=unresolved[index], field=concept if concept in FIELD_NAMES else None,
                                      operation=None if concept in FIELD_NAMES else concept, origin='semantic',
                                      checklist_property=property_name, checklist_form=expression)
    requirements = [accepted.get(item.span.index, item) if item.origin == 'unresolved' else item
                    for item in plan.requirements]
    return plan.model_copy(update={'requirements': unique_requirements(requirements)}), len(draft.items) - len(accepted), len(accepted), decisions


def proposal_reason(concept, span, presentation):
    if span is None:
        return 'span_already_resolved_or_unknown'
    if concept in presentation.exclusions:
        return 'excluded_by_request'
    if CLINICAL_REQUEST.search(span.text):
        return 'unsupported_scope'
    if concept == 'summarize' and not overview_requested(span.text):
        return 'overview_not_requested'
    if concept in PARAMETERIZED:
        return 'parameter_not_established'
    if span.requested:
        return None if concept in span.requested else 'outside_requested_relationship'
    if concept == 'member_id':
        return 'identifier_not_requested'
    if span.role != 'open' and concept not in ROLE_CONCEPTS[span.role]:
        return 'wrong_semantic_role'
    if concept in FIELD_NAMES:
        topic = span.referent or span.topic
        if topic in FACT_TOPICS and concept not in FACT_TOPICS[topic]:
            return 'wrong_topic'
        if topic in {'workflow', 'documents'} and concept in FACT_TOPICS['referral']:
            return 'wrong_event'
        if not topic and span.role == 'open':
            return 'no_independent_field_evidence'
        if span.contextual and not topic:
            return 'unbound_reference'
        # A topic alone cannot establish the requested attribute. An explicit
        # interrogative role, or an independently detected head, is needed.
        if span.role == 'open':
            return 'no_independent_field_evidence'
    if concept == 'approval' and not re.search(r'\b(?:approv\w*|sign[- ]off|rejected|workflow)\b', span.text):
        return 'operation_not_requested'
    if concept == 'conflicts' and not re.search(r'\b(?:conflict\w*|disagree\w*|inconsisten\w*|competing)\b', span.text):
        return 'operation_not_requested'
    operation_cues = {
        'missing': r'\b(?:need\w*|collect\w*|obtain\w*|missing|outstanding|left|pending|yet|due|arriv\w*)\b',
        'inventory': r'\b(?:received|available|on file|in hand|on hand|saved|uploaded|have)\b',
        'completeness': r'\b(?:ready|complete\w*|sorted|finish\w*|prepared|all)\b',
        'blockers': r'\b(?:block\w*|prevent\w*|stopp\w*|obstacle\w*)\b',
    }
    checklist = checklist_request(span.text, span.topic)
    if checklist and concept in {'missing', 'inventory', 'completeness'}:
        return None if checklist[0] == concept else 'wrong_checklist_property'
    if concept in operation_cues and not re.search(operation_cues[concept], span.text):
        return 'operation_not_requested'
    if concept == 'actions' and not re.search(
            r'\b(?:do|next|proceed|step|action|collect|request|handle|finish|clos\w*|ask|need\w*|should|must)\b',
            span.text):
        return 'operation_not_requested'
    return None


def count_words(text):
    """Hyphenated names, identifiers and contractions count as single words."""
    return len(re.findall(r"[^\W_]+(?:[-’'][^\W_]+)*", text, flags=re.UNICODE))
