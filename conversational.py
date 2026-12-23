"""Interpret case-thread requests and execute only verified, read-only requirements."""

import re
import unicodedata
from difflib import get_close_matches
from time import perf_counter
from uuid import uuid4

import rag
import request_scope as scope_rules
from answer_cache import AnswerCache, ms
from assistant_planning import DATE_CLARIFICATION, make_plan, model_interpret
from assistant_policy import (CLINICAL_REQUEST, POLICY_REVISION, authorized_fields, contains_restricted,
                              overview_requested, project_source_labels, restricted_values)
from assistant_presentation import present
from case_evidence import FIELD_NAMES
from query_plan import Anchor, EVENT_TOPICS, MAX_REQUIREMENTS, Outcome, Route, Turn, proposal_reason, topic_for, unique_requirements


MEMORY = AnswerCache(512, 1800)
VOCABULARY = {
    'which', 'where', 'what', 'when', 'referral', 'referred', 'referring', 'clinic', 'facility',
    'appointment', 'insurance', 'coverage', 'member', 'identifier', 'reference', 'deductible',
    'documents', 'paperwork', 'forms', 'missing', 'pending', 'approval', 'approved', 'conflicts',
    'summary', 'summarize', 'requested', 'service', 'destination', 'complete', 'requirements',
}
COMMON_WORDS = {'were', 'here', 'then', 'there', 'that', 'when', 'where', 'than', 'while', 'with',
                'have', 'will', 'tell', 'more', 'most', 'sent', 'left', 'name', 'from', 'some', 'word',
                'sender', 'sending', 'carrier', 'origin', 'receive', 'receiver', 'policy', 'insured', 'prior',
                'former', 'until', 'under', 'without', 'does', 'those', 'hers', 'their', 'doubt', 'route', 'date'}


def normalize(question, context):
    canonical = unicodedata.normalize('NFKC', question).translate({0x2019: "'", 0x2011: '-'})
    clean = rag.normalize_question(canonical)
    clean = re.sub(r"\b(what|who|where|how)s(?=\s|[?!]|$)", r'\1 is', clean)
    clean = re.sub(r'([?!])\1+', r'\1', clean)
    protected = set(re.findall(r'\w+', context.case['name'].casefold()))
    protected.update(word.casefold() for word in re.findall(r'\b[A-Z][A-Za-z]+(?=\s+[A-Z]|[\'’-])', canonical))
    for matches in context.evidence.values():
        for value, _ in matches.values():
            protected.update(re.findall(r'\w+', value.casefold()))

    def fix(match):
        word = match[0]
        if word in protected or word in VOCABULARY or word in COMMON_WORDS or word + 's' in VOCABULARY:
            return word
        matches = get_close_matches(word, VOCABULARY, n=2, cutoff=.79)
        if len(matches) != 1:
            return word
        candidate = matches[0]
        if any(word[:i] + word[i + 1:] == candidate for i in range(len(word))):
            return candidate
        if any(candidate[:i] + candidate[i + 1:] == word for i in range(len(candidate))):
            return candidate
        if len(candidate) == len(word) and sum(a != b for a, b in zip(candidate, word)) == 1:
            return candidate
        if any(word[:i] + word[i:i + 2][::-1] + word[i + 2:] == candidate for i in range(len(word) - 1)):
            return candidate
        return word

    return re.sub(r"(?<![\w'-])[a-z]{4,}(?![\w'-])", fix, clean)


def bind_fields(result, req, context, scope):
    """Keep claims and competing alternatives bound to the requested case field."""
    def bound(field, item):
        return any(value == item['value'] and source == item['citation']
                   for value, source in context.evidence.get(field, {}).values())

    if any(item['field'] not in scope or (req.field and item['field'] != req.field) or not bound(item['field'], item)
           for item in result['claims']):
        result.update(claims=[], status='insufficient_evidence', message='The requested field could not be verified.')
        result['presentation'].pop('groups', None)
    ids = {label: field for field, label in FIELD_NAMES.items()}
    conflicts = []
    for group in result['conflicts']:
        field = ids.get(group['field'])
        if field in scope and (not req.field or field == req.field) and all(bound(field, item) for item in group['values']):
            conflicts.append({**group, 'field_id': field})
    if result['conflicts'] and not conflicts:
        result.update(status='insufficient_evidence', message='The competing values could not be verified.')
    result['conflicts'] = conflicts


def execute(query, req, context, provider, presentation):
    """Recheck proposal scope before any document values reach the executor."""
    if CLINICAL_REQUEST.search(req.span.text):
        req = req.model_copy(update={'field': None, 'operation': None, 'origin': 'unsupported'})
    elif (req.operation == 'summarize' and not (overview_requested(req.span.text)
            or query.task == 'summarize' and not query.question.strip())) or (
            req.origin == 'semantic' and proposal_reason(req.field or req.operation, req.span, presentation)):
        req = req.model_copy(update={'field': None, 'operation': None, 'origin': 'unresolved'})
    scope = authorized_fields(req, presentation.exclusions)
    if req.field and req.field not in scope:
        req = req.model_copy(update={'field': None, 'operation': None, 'origin': 'unresolved'})
    operation = req.execution()
    span_query = query.model_copy(update={'question': req.span.text})
    if req.operation == 'blockers':
        result = rag.answer(span_query, context, provider, resolved=('conflicts', []), model_allowed=False,
                            allowed_fields=scope)
        notes = [rag.outstanding_text(result['checklist'])]
        if context.packet['conflicts']:
            notes.append('Conflicting information still needs review.')
        if context.workflow and context.workflow['status'] == 'awaiting_approval':
            notes.append(rag.WORKFLOW_NOTES['awaiting_approval'])
        if not any(notes) and result['recommendation']['branch'] == 'insufficient_evidence':
            notes.append(rag.ACTION_REASONS['insufficient_evidence'])
        result.update(task='blockers', message=' '.join(filter(None, notes)) or 'No packet blockers were found.')
        result['presentation'].update(has_missing=bool(result['missing']),
                                      has_outstanding=result['checklist']['present'] != result['checklist']['total'])
    else:
        if req.operation == 'event_date':
            operation = ('question', [])
        result = rag.answer(span_query, context, provider, resolved=operation, model_allowed=False,
                            excluded_fields=presentation.exclusions, allowed_fields=scope,
                            checklist_property=req.checklist_property, checklist_form=req.checklist_form)
        if req.operation == 'event_date':
            result.update(task='event_date', status='insufficient_evidence',
                          message=f'The current case evidence does not verify the date of that {req.dimension or "recorded"} event.')
        if req.operation == 'approval' and req.dimension == 'authority':
            result.update(status='insufficient_evidence',
                          message='The case records do not verify your personal approval authority.')
    bind_fields(result, req, context, scope)
    if req.field and result['status'] == 'ok' and not any(claim['field'] == req.field for claim in result['claims']):
        result.update(status='insufficient_evidence', message='The requested field could not be verified.')
    # Internal evidence retains the stored filename for exact binding. The
    # response projection uses only the server-assigned category and ordinal.
    try:
        result = project_source_labels(result, context.citation_labels)
    except ValueError:
        result = limited_response(result, context, 'The requested source could not be safely verified.')
    result.update(related=[], fallback=None)
    if req.operation != 'summarize' and not (req.operation == 'identity' and req.dimension == 'name'):
        result['case'] = {'id': context.case['id']}
    if req.operation not in {'summarize', 'actions', 'blockers', 'completeness'}:
        result.update(recommendation=None, actions=[])
    disposition = {'ok': 'verified', 'insufficient_evidence': 'unavailable', 'conflicting_evidence': 'conflicting',
                   'unsupported_question': 'unsupported'}[result['status']]
    if req.origin == 'unresolved':
        disposition = 'unresolved'
        result['message'] = 'I could not safely interpret this part of the request.'
    if req.origin == 'unsupported' and rag.unsupported_text(req.span.text) == rag.unsupported_text(''):
        result['message'] = 'The referral packet cannot verify the requested clinical or administrative information.'
    if req.origin == 'unsupported':
        reason = {
            'withheld': 'I’ve left out the private details you asked me to omit.',
            'transfer': 'I can’t send private identifiers to another person or organization.',
            'property': 'I can’t verify that detail about the identifier from this packet. I’ve kept its value private.',
        }.get(req.dimension) or scope_rules.limitation(req.span.text)
        if reason:
            result = limited_response(result, context, reason)
            result['status'] = 'unsupported_question'
            disposition = 'unsupported'
    elif disposition == 'verified':
        if req.dimension == 'closure':
            result['message'] = result['message'].removeprefix('Yes. ') + ' The checklist alone does not authorize case closure.'
        if req.field and len(result['claims']) == 1:
            result['message'] = scope_rules.confirmation(req.span.text, result['claims'][0]) + result['message']
    if contains_restricted(result, restricted_values(context, scope)):
        result = limited_response(result, context, 'The requested information could not be safely verified.')
        disposition = 'unavailable'
    return Outcome(requirement=req, disposition=disposition, message=result['message']), result


def limited_response(result, context, message):
    """Discard all data projections if the response would expose restricted values."""
    result.update(case={'id': context.case['id']}, status='insufficient_evidence', task='question',
                  message=message, claims=[], conflicts=[], related=[], fallback=None, checklist=None,
                  missing=None, recommendation=None, workflow=None, actions=[], unverified=[],
                  presentation={'contract_revision': 4, 'copy_text': message})
    return result


def combine(results):
    if len(results) == 1:
        return results[0]
    return {**results[0], 'task': 'combined', 'message': ' '.join(result['message'] for result in results),
            **{key: [item for result in results for item in result[key]]
               for key in ('claims', 'related', 'unverified', 'conflicts')},
            **{key: next((result[key] for result in results if result[key] is not None), None)
               for key in ('workflow', 'checklist', 'missing', 'recommendation')},
            'presentation': {key: any(result['presentation'].get(key) for result in results)
                             for key in ('has_missing', 'has_outstanding')}}


def next_turn(previous, outcomes, plan):
    if plan.reset_context:
        previous = None
    anchors = list(previous.anchors if previous else ())
    recent = {}
    for outcome in outcomes:
        if outcome.disposition != 'verified':
            continue
        req = outcome.requirement
        topic = topic_for(req)
        fields, operations = recent.setdefault(topic, ([], []))
        if req.field:
            fields.append(req.field)
        if req.operation:
            operations.append(req.operation)
    for topic, (fields, operations) in recent.items():
        anchors = [Anchor(topic=topic, fields=tuple(fields), operations=tuple(operations)),
                   *(anchor for anchor in anchors if anchor.topic != topic)]
    pending = ('event' if plan.clarification == DATE_CLARIFICATION else
               previous.pending if previous and not recent and not plan.clarification else None)
    events = tuple(dict.fromkeys(topic_for(item.requirement) for item in outcomes
                                if item.disposition in {'verified', 'unavailable', 'conflicting'}
                                and topic_for(item.requirement) in EVENT_TOPICS))
    if not events and not recent and previous:
        events = previous.event_candidates
    focus = (plan.focus_topic or next(reversed(recent))) if recent else previous.focus_topic if previous else None
    if len(events) == 1 and not recent:
        focus = events[0]
    return Turn(anchors=tuple(anchors[:4]), event_candidates=events, focus_topic=focus, pending=pending,
                presentation=plan.presentation)


def answer(query, context, provider, timings=None, signature=None):
    started = perf_counter()
    timings = {} if timings is None else timings
    scope = (POLICY_REVISION, context.case['id'], query.conversation, signature)
    memory_enabled = query.conversation is not None and signature is not None
    prior = MEMORY.get(query.previous_turn) if memory_enabled and query.previous_turn else None
    previous = prior[1] if prior and prior[0] == scope else None
    text = normalize(query.question, context)
    plan = make_plan(query, text, previous, context.case)
    open_spans = any(item.origin == 'unresolved' and item.span.text.strip() for item in plan.requirements[:MAX_REQUIREMENTS])
    route = Route.NEEDS_SEMANTIC_PLANNING if open_spans else Route.DIRECT_COMPLETE
    reason = completion = None
    planner = {'calls': 0, 'accepted': 0, 'rejected': 0, 'proposal_count': 0, 'proposed': [], 'decisions': [],
               'cache_hit': False, 'cached_accepted': 0}
    if open_spans and not plan.clarification and query.mode != 'retrieval':
        plan, reason, completion, planner = model_interpret(plan, previous, provider, timings, scope if signature else None)
    normalized = query.model_copy(update={'question': text})
    plan = plan.model_copy(update={'requirements': unique_requirements(plan.requirements)})
    executable = plan.requirements[:MAX_REQUIREMENTS]
    executed = [execute(normalized, item, context, provider, plan.presentation) for item in executable]
    if plan.clarification:
        # Clarification has precedence over any candidate diagnostic fields.
        executed = [execute(normalized, executable[0].model_copy(update={'field': None, 'operation': None,
                                                                       'origin': 'unresolved'}),
                            context, provider, plan.presentation)]
    outcomes = [outcome for outcome, section in executed]
    outcomes.extend(Outcome(requirement=item, disposition='unresolved', message='Not processed within the request limit.')
                    for item in plan.requirements[MAX_REQUIREMENTS:])
    result = combine([section for _, section in executed])
    # Overlapping explicit summary and field requests may share an assertion.
    # Deduplicate only identical field/value/source bindings, never alternatives.
    result['claims'] = list({(item['field'], item['value'], item['citation']['id'], item['citation']['version'],
                             item['citation']['page'], item['citation']['line']): item
                            for item in result['claims']}.values())
    verified_fields = {item.requirement.field for item in outcomes
                       if item.disposition == 'verified' and item.requirement.field}
    missing_verified = verified_fields - {claim['field'] for claim in result['claims']}
    statuses = {item.disposition for item in outcomes}
    fallback = reason and not planner['accepted']
    if plan.clarification or statuses == {'unresolved'}:
        result.update(status='clarification' if query.conversation else 'unsupported_question',
                      message=plan.clarification or 'Could you specify the case field or packet action you need?')
        route = Route.MODEL_UNAVAILABLE if reason in {'not_configured', 'ollama_unavailable', 'model_unavailable',
                                                       'model_not_local', 'model_timeout'} else Route.NEEDS_CLARIFICATION
    elif 'conflicting' in statuses:
        result['status'] = 'conflicting_evidence'
        if len(statuses) > 1:
            route = Route.PARTIALLY_RESOLVED
    elif statuses == {'verified'}:
        result['status'] = 'ok'
        if planner['calls'] or planner['cache_hit']:
            route = Route.NEEDS_SEMANTIC_PLANNING
    elif statuses == {'unsupported'}:
        result['status'] = 'unsupported_question'
        route = Route.UNSUPPORTED
    else:
        result['status'] = 'partial' if query.conversation and len(statuses) > 1 else 'insufficient_evidence'
        if len(statuses) > 1:
            route = Route.PARTIALLY_RESOLVED
    if plan.too_many:
        result['status'] = 'partial' if query.conversation else 'insufficient_evidence'
        route = Route.PARTIALLY_RESOLVED
    result['timings'] = timings
    if planner['calls'] or reason:
        result.update(generated=bool(planner['accepted']), reason=reason, generation_ms=timings.get('planning_inference_ms'),
                      tokens=completion.tokens if completion else 0, model_load_ms=completion.load_ms if completion else None,
                      answer_mode='fallback' if fallback else 'ai' if planner['accepted'] else 'retrieval')
    if planner['cache_hit']:
        result['answer_mode'] = 'cached'
        result['cache']['answer'] = True
    result['routing'] = route.value
    result['requirements'] = [outcome.model_dump(exclude={'requirement': {'span': {'text'}}}) for outcome in outcomes]
    result['planner'] = planner
    result['presentation']['interpretation'] = ('semantic_cache' if planner['cache_hit'] else
                                                'semantic_model' if planner['accepted'] else 'semantic_fallback' if fallback
                                                else 'contextual' if previous and any(item.requirement.span.contextual
                                                     and item.requirement.span.topic == getattr(previous.latest, 'topic', None)
                                                     for item in outcomes) else 'deterministic')
    result['presentation']['operations'] = [outcome.requirement.operation for outcome in outcomes if outcome.requirement.operation]
    if not plan.clarification and statuses != {'unresolved'}:
        present(result, plan, executed)
    if plan.too_many:
        result['presentation']['format_notice'] = f'Only the first {MAX_REQUIREMENTS} requirements were processed.'
    result['presentation']['incomplete'] = any(item.disposition in {'unresolved', 'unsupported', 'unavailable'} for item in outcomes) and len(outcomes) > 1
    if missing_verified:
        # A verified field must survive aggregation with its bound claim.
        # Never present a successful narrative or copy without that evidence.
        result = limited_response(result, context, 'The requested fields could not all be safely verified.')
        result['presentation']['incomplete'] = True
        result['routing'] = Route.PARTIALLY_RESOLVED.value
        result['requirements'] = []
        outcomes = []
    permitted = set().union(*(authorized_fields(outcome.requirement, plan.presentation.exclusions)
                              for outcome in outcomes if outcome.disposition in {'verified', 'conflicting'}))
    if contains_restricted(result, restricted_values(context, permitted)):
        result = limited_response(result, context, 'The requested information could not be safely verified.')
        result['requirements'] = []
        outcomes = []
    result['presentation']['contract_revision'] = 5
    result['presentation'].setdefault('copy_text', result['message'])
    if memory_enabled:
        token = uuid4().hex
        MEMORY.put(token, (scope, next_turn(previous, outcomes, plan)))
        result['turn'] = token
    result['ms'] = ms(started)
    return result
