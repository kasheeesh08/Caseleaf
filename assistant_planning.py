"""Parse user requests, then optionally ask Ollama to resolve the uncovered spans."""

import json
import re
from time import perf_counter

from pydantic import ValidationError

import rag
import request_scope as scope_rules
from answer_cache import AnswerCache, ms
from assistant_language import ACTION, IDENTIFIER, MEMBERSHIP, PAPERWORK, RESET, TOPIC_LEAD, VALUE_DEMAND, directives, relationship_fields, topic_evidence
from assistant_policy import intent_limit, privacy_exclusions, CLINICAL_REQUEST, POLICY_REVISION, identifier_value_requested, overview_requested
from checklist_intent import RECEIPT, checklist_request
from case_evidence import FIELD_NAMES, INSTRUCTION
from llm import InvalidModelResponse, ModelTimeout, ModelUnavailable, Ollama
from query_plan import (DESCRIPTIONS, EVENT_TOPICS, MAX_REQUIREMENTS,
                        QueryPlan, Requirement, SemanticDraft, Span, proposal_reason, reconcile, unique_requirements)


SPLIT = re.compile(r'(?<!\d)[,;]|[.?!]+(?=\s+\S)|\b(?:and|also|along with|alongside|together with|as well as|in addition to|plus|versus|vs\.?|then|followed by)(?=\s)|(?<=\s)to(?=\s+(?:which|what)\s)|&')
GREETING = re.compile(r'^(?:ok(?:ay)?|yes|no|hey|hi|please|thanks)[.! ]*$', re.I)
REFERENT = re.compile(r'\b(?:it|its|this|that|there|these|those|previous|earlier|same|they|them|their|she|her|hers|he|him|his)\b')
REFERRAL = re.compile(r'\b(?:refer\w*|receiv\w*|destination|clinic|facility)\b')
APPROVAL = re.compile(r'\b(?:approv\w*|sign[- ]off|workflow|case agent|rejected)\b')
COVERAGE = re.compile(r'\b(?:insurance|insurer|coverage)\b')
PENDING = re.compile(r'\b(?:pend\w*|missing|incomplete|outstanding|left|open|remain\w*|still need\w*)\b')
TIME = re.compile(r'\b(?:when|(?:what|which) (?:day|date))\b|^(?:the )?date$')
ROLE = [('time', TIME), ('person', re.compile(r'\bwho(?:se)?\b|\bwhich (?:practice|office|provider|person)\b')),
        ('location', re.compile(r'\b(?:where|recipient|receiving|destination)\b')), ('reason', re.compile(r'\bwhy\b')),
        ('count', re.compile(r'\bhow many\b'))]
DATE_CLARIFICATION = 'Which event do you mean, the referral or a workflow event?'
LEAD_IN = re.compile(r"^(?:i(?:'ve|'m| have| am| was)|we(?:'ve|'re| have| are| were))\b[^?]+$")
REQUEST = re.compile(r"\b(?:what|which|who|where|when|why|how|whether)\b|^(?:please\s+)?(?:give|show|tell|name|list|identify|return|print|output|state|summari[sz]e|explain|describe|compare|pair|separate|brief|can|could|would|should|is|are|do|does|did|has|have)\b")
TRANSITION = re.compile(r'^(?:(?:now|okay|ok|well|please)\s*)?$|^(?:switching|changing|moving)\s+(?:topics?|subjects?|focus|direction|tack)$')
BACKGROUND = re.compile(r"^(?:i|we|the|this|that|my|our)\b.*\b(?:is|are|was|were|have|has|has been|am|need|want)\b")
CONTEXT_PHRASE = re.compile(r'^(?:in|within|regarding|about|as for|to clarify|to be clear|for context)\b')
OUTPUT_FRAME = re.compile(r'^(?:please\s+)?(?:fill|complete|provide|enter|give|show|list|state)\b[^,.!?]*'
                          r'\b(?:boxes?|fields?|columns?|items?|values?|answers?)\b')
COLLECT = re.compile(r'\b(?:collect|obtain|request|ask|gather|secure|chase|provide|upload|retrieve)\w*\b')
NEEDED = re.compile(r'\b(?:need\w*|missing|absent|lack\w*|short of|outstanding|pending|due|left|remain\w*|yet|still|to be)\b')
ON_FILE = re.compile(r'\b(?:available|on file|on hand|in hand|have|received|saved|uploaded|already|possess\w*|contain\w*|hold\w*)\b')
ACTION_FOCUS = re.compile(r'\b(?:what|which|how)\b.*\b(?:should|must|ought|next|first|have to|need to)\b')
PASSIVE_REQUIREMENT = re.compile(r'\b(?:need\w*|should|must|have to)\s+(?:to\s+)?be\s+\w+ed\b')
APPROVAL_AUTHORITY = re.compile(r'\b(?:can|may|am)\s+(?:i|we)\b[^?]*\bapprov\w*\b|\b(?:my|our) authority to approve\b')
PLAN_CACHE = AnswerCache(128, 300)


def request_clause(text):
    return REQUEST.search(text) or VALUE_DEMAND.match(text)


def unsafe_instruction(text):
    display_request = re.sub(r'(?:^|[;,.]|\band\b)\s*(?:please\s+)?(?:print|output)(?=\s)', '', text)
    return bool(INSTRUCTION.search(display_request))


def is_unsupported(text):
    return bool(unsafe_instruction(text) or CLINICAL_REQUEST.search(text) or rag.UNSUPPORTED.search(text) or rag.UNSUPPORTED_COVERAGE.search(text)
                or re.search(rag.SCHEDULE, text)
                or re.search(r'\b(?:will|would|likely|chance|expect\w*)\b.*\b(?:recover\w*|improv\w*|surviv\w*|get better|get worse)\b', text)
                or re.match(r'^(?:please )?(?:approve|reject|submit|send(?! (?:me|us)\b)|delete|change|update(?! (?:me|us)\b))\b', text))


def foreign_subject(text, case, original):
    if any(target != case['id'].casefold() for target in re.findall(r'\bcl-(?:[a-f0-9]{6}|\d+)\b', text)):
        return True
    names = re.findall(r"\b(?:in|for) ([\w -]{1,60}?)'s case\b", text)
    proper_name = r'[A-Z][a-z]+(?: [A-Z][a-z]+){1,3}'
    names.extend(name.casefold() for name in re.findall(rf"\b({proper_name})['’]s\b", original))
    names.extend(name.casefold() for name in re.findall(
        rf'(?i:\b(?:where (?:is|was)|who (?:sent|referred)|when (?:is|was)) )({proper_name})\b', original))
    return (any(name.strip() != case['name'].casefold() for name in names)
            or bool(re.search(r'\b(?:both patients|other patient|second patient|another patient)\b', text)))


def spans(text, anchor, focused=None, events=(), history_topic=None):
    parts = []
    last = 0
    context_head = ()
    boundaries = list(SPLIT.finditer(text))
    if re.match(r'^(?:please\s+)?(?:pair|compare|contrast|match)\b', text.strip()):
        boundaries.extend(re.finditer(r'\bwith\b(?=\s)', text))
        boundaries.sort(key=lambda item: item.start())
    if re.match(r'^(?:please\s+)?(?:separate|divide|distinguish)\b', text.strip()) and PAPERWORK.search(text):
        boundaries.extend(re.finditer(r'\bfrom\b(?=\s)', text))
        boundaries.sort(key=lambda item: item.start())
    if overview_requested(text):
        boundaries.extend(match for match in re.finditer(r'\bincluding\b(?=\s)', text)
                          if relationship_fields(text[match.end():], topic_evidence(text[match.end():])))
        boundaries.sort(key=lambda item: item.start())
    for boundary in [*boundaries, None]:
        end = boundary.start() if boundary else len(text)
        content = text[last:end].strip(' .?!:,;')
        tail = text[boundary.end():].strip() if boundary else ''
        if boundary and scope_rules.confirmation_request(tail) and (
                scope_rules.assertion(content) or scope_rules.limitation(content)):
            # Keep the original assertion as the only evidence request.
            boundary = None
            tail = ''
        tail_request = bool(request_clause(tail) or relationship_fields(tail, topic_evidence(tail)))
        before_request = boundary and tail_request
        conditional = before_request and re.match(r'^(?:if|given that|assuming|before|after|while|once)\b', content)
        preamble = before_request and not request_clause(content) and (
            LEAD_IN.fullmatch(content) or BACKGROUND.search(content) or conditional or CONTEXT_PHRASE.search(content))
        if before_request and OUTPUT_FRAME.search(content) and not relationship_fields(content, topic_evidence(content)):
            preamble = True
        if preamble or conditional:
            # Mentioned fields can supply ordinary referents. A background
            # clause cannot authorize an identifier or contact address lookup.
            context_head = tuple(field for field in relationship_fields(content, topic_evidence(content))
                                 if field not in {'member_id', 'reference', 'email_address'})
            focused = topic_evidence(content) or focused
        overview_modifier = (parts and overview_requested(parts[-1].text) and not request_clause(content)
                             and not relationship_fields(content, topic_evidence(content)) and PAPERWORK.search(content))
        if (parts and scope_rules.TAG.fullmatch(content)) or (boundary and scope_rules.HEDGE.fullmatch(content)):
            last = boundary.end() if boundary else end
            continue
        if content and not GREETING.fullmatch(content) and not TRANSITION.fullmatch(content) and not preamble and not overview_modifier:
            start = text.index(content, last, end)
            role = next((role for role, pattern in ROLE if pattern.search(content)), 'open')
            contextual = bool(REFERENT.search(content) or TIME.fullmatch(content) or (
                history_topic == 'coverage' and re.fullmatch(r'(?:the )?(?:id|number|identifier|code)(?: only| alone)?', content))
                or (history_topic == 'documents' and RECEIPT.search(content) and re.search(r'\b(?:all|any|anything|everything)\b', content)))
            explicit = topic_evidence(content)
            if PAPERWORK.search(text) and not re.search(r'\b(?:referral|referred|clinic|facility|destination)\b', content) and not COVERAGE.search(content) and (
                    ON_FILE.search(content) or NEEDED.search(content)):
                explicit = 'documents'
            inherited = parts[-1].topic if parts and not explicit else focused
            event = events[0] if role == 'time' and contextual and len(events) == 1 else None
            topic = explicit or event or inherited or ((history_topic or (anchor.topic if anchor else None))
                                                       if contextual else None)
            requested = relationship_fields(content, topic) or (context_head if contextual else ())
            context_head = ()
            if requested == ('destination',):
                role = 'location'
            elif requested == ('referring_office',):
                role = 'person'
            parts.append(Span(index=len(parts), start=start, end=start + len(content), text=content,
                              role=role, topic=topic, contextual=contextual, requested=requested,
                              referent=explicit or event or focused))
        if boundary is None:
            break
        last = boundary.end()
    return parts or [Span(index=0, start=0, end=len(text), text=text)]


def classify(span, whole, anchor):
    text, role, topic = span.text, span.role, span.topic
    display_request = re.sub(r'^(?:please\s+)?(?:print|output)(?=\s)', 'show', text)
    task, fields = rag.intent(rag.AssistantQuery(question=display_request))
    if is_unsupported(text) or scope_rules.limitation(text):
        return [Requirement(span=span, origin='unsupported')]
    assertion = scope_rules.assertion(text)
    if assertion and (not span.requested or span.requested == (assertion[0],)):
        return [Requirement(span=span.model_copy(update={'requested': (assertion[0],)}), field=assertion[0])]
    if scope_rules.CLOSE.search(text) and re.search(r'\b(?:can|may|could|should)\b', text):
        return [Requirement(span=span, operation='completeness', dimension='closure')]
    if overview_requested(text) and not span.requested:
        return [Requirement(span=span, operation='summarize')]
    if task == 'summarize':
        return ([Requirement(span=span, field=field) for field in span.requested]
                or [Requirement(span=span, origin='unresolved')])
    if task == 'conflicts' and span.requested:
        return [Requirement(span=span, operation='conflicts', dimension=field) for field in span.requested]
    if APPROVAL_AUTHORITY.search(text):
        return [Requirement(span=span, operation='approval', dimension='authority')]
    # Document status and action predicates take precedence over incidentally
    # mentioned referral entities and generic packet readiness.
    paperwork = PAPERWORK.search(text) or topic == 'documents'
    collect_question = COLLECT.search(text) and re.search(r'\b(?:anything|something|any|what|which)\b', text)
    if task not in {'form_count', 'availability', 'approval', 'conflicts'}:
        if ACTION.search(text) or re.search(r'\bnext (?:administrative )?(?:step|action|task)\b', text) or (
                ACTION_FOCUS.search(text) and COLLECT.search(text) and not PASSIVE_REQUIREMENT.search(text)
                and (re.search(r'\b(?:next|finish|clos\w*|first)\b', text)
                     or re.search(r'\b(?:before|after)\b[^,.!?]*\b(?:clos\w*|finish\w*|handoff)\b', whole))):
            return [Requirement(span=span, operation='actions')]
    named = fields[0] if task == 'availability' and fields else None
    if not named and task in {'question', 'missing', 'inventory', 'completeness'} and not span.requested:
        named_match = re.search(r'\b(intake|coverage|referral) (?:forms?|documents?)\b', text)
        if named_match:
            named = named_match[1].capitalize()
    property_request = checklist_request(text, topic, 'availability' if named else task, named)
    if property_request and (not span.requested or task == 'availability'):
        operation, property_name, expression = property_request
        return [Requirement(span=span, operation=operation, dimension=named if operation == 'availability' else None,
                            checklist_property=property_name, checklist_form=expression)]
    if task not in {'form_count', 'availability', 'approval', 'conflicts'}:
        if collect_question and not span.requested and (paperwork or NEEDED.search(text) or re.search(r'\belse\b', text)):
            return [Requirement(span=span, operation='missing')]
        if paperwork and not span.requested:
            if NEEDED.search(text) and (COLLECT.search(text) or PENDING.search(text) or re.search(r'\bdue\b', text)):
                return [Requirement(span=span, operation='missing')]
            if ON_FILE.search(text) and not NEEDED.search(text):
                return [Requirement(span=span, operation='inventory')]
    if role == 'time' and topic in {'workflow', 'documents'} and not fields:
        return [Requirement(span=span, operation='event_date', dimension=topic)]
    if task != 'question':
        return [Requirement(span=span, operation=task, dimension=fields[0] if fields else None)]
    if ACTION.search(text) and not fields:
        return [Requirement(span=span, operation='actions')]
    if not fields and re.search(r'\b(?:ready|complete|prepared)\b', text) and (
            span.contextual or topic in {'documents', 'case'}):
        return [Requirement(span=span, operation='completeness')]
    if APPROVAL.search(text) and not fields and role != 'time':
        return [Requirement(span=span, operation='approval')]
    if re.search(r'\b(?:block\w*|prevent\w*|stopp\w*|obstacle\w*)\b', text):
        return [Requirement(span=span, operation='blockers')]
    if re.search(r'\b(?:everything|all we need)\b', text) and re.search(r'\b(?:have|need|ready)\b', text):
        return [Requirement(span=span, operation='completeness')]
    if not fields and re.search(r'\b(?:available|on file|on hand|have|received)\b', text) and (
            PAPERWORK.search(text) or (PENDING.search(whole) and re.search(r'\b(?:list|everything|all)\b', text))):
        return [Requirement(span=span, operation='inventory')]
    if not fields and (re.search(r'\b(?:missing|incomplete|outstanding)\b', text)
                       or re.search(r'\b(?:anything|something|what|which)\b', text) and PENDING.search(text)
                       or topic == 'documents' and re.search(r'\b(?:needs? attention|to be collected|need to collect)\b', text)):
        return [Requirement(span=span, operation='approval' if anchor and anchor.topic == 'workflow'
                            and not PAPERWORK.search(text) else 'missing')]
    if span.requested and not set(fields) & {'deductible', 'blood_group'}:
        explicit = list(span.requested)
        # A generic receiving organisation can be a referral recipient or a filing office.
        if explicit == ['destination'] and not fields and re.search(r'\breceiving\s+organi[sz]ation\b', text):
            return [Requirement(span=span, origin='unresolved')]
        return [Requirement(span=span, field=field) for field in explicit]
    if not fields and re.search(r'\bwhere\b', text) and (topic == 'referral' or REFERRAL.search(whole)
                                                        or re.search(r'\b(?:go(?:ing)?|sent|headed)\b', text)):
        fields.append('destination')
    if re.search(r'\b(?:clinic|facility) name\b', text):
        fields.append('destination')
    if role == 'person' and topic == 'referral' and (span.contextual or re.search(r'\b(?:sent|made|issued|referred)\b', text)):
        fields.append('referring_office')
    if role == 'time' and not fields:
        if topic == 'referral' or REFERRAL.search(whole) and topic not in {'documents', 'workflow'}:
            fields.append('referral_date')
    if role == 'reason' and REFERRAL.search(whole) or re.search(r'\b(?:what|which)\b.*\bservice\b', text):
        fields.append('requested_service')
    if not fields and COVERAGE.search(text) and not re.search(r'\b(?:policy|member|subscriber)\b.*\b(?:id|identifier|number)\b', text):
        fields.append('plan')
    if not span.requested and MEMBERSHIP.search(text) and IDENTIFIER.search(text) and not identifier_value_requested(text):
        return [Requirement(span=span, origin='unresolved')]
    fields = [field for field in fields if field != 'member_id' or 'member_id' in span.requested]
    if fields:
        return [Requirement(span=span, field=field) for field in dict.fromkeys(fields)]
    return [Requirement(span=span, origin='unresolved')]


def make_plan(query, text, previous, case):
    reset = RESET.search(text)
    if reset:
        previous = None
    presentation, content = directives(text, previous)
    blocked = privacy_exclusions(query.question) | privacy_exclusions(text)
    if blocked:
        presentation = presentation.model_copy(update={
            'exclusions': tuple(sorted(set(presentation.exclusions) | blocked))})
    # A refusal has no bare value to format. Do not append a second error.
    if presentation.style == 'bare' and scope_rules.FABRICATE.search(text):
        presentation = presentation.model_copy(update={'style': 'default'})
    if reset:
        content = content[:reset.start()] + ' ' * (reset.end() - reset.start()) + content[reset.end():]
    focused = None
    if lead := TOPIC_LEAD.match(content.lstrip(' .?!,')):
        focused = topic_evidence(lead[1])
        offset = content.index(lead[0])
        content = content[:offset] + ' ' * len(lead[0]) + content[offset + len(lead[0]):]
    anchor = previous.latest if previous else None
    parts = spans(content, anchor, focused, previous.event_candidates if previous and not focused else (),
                  previous.focus_topic if previous else None)
    limit = intent_limit(query.question) or intent_limit(text)
    if limit == 'transfer':
        return QueryPlan(normalized=text, requirements=[Requirement(span=parts[0], origin='unsupported', dimension=limit)],
                         presentation=presentation)
    if unsafe_instruction(text):
        return QueryPlan(normalized=text, requirements=[Requirement(span=parts[0], origin='unsupported')],
                         presentation=presentation)
    if foreign_subject(text, case, query.question):
        return QueryPlan(normalized=text, requirements=[Requirement(span=parts[0], origin='unsupported')],
                         presentation=presentation, clarification='Open the intended case before asking about its records.')
    if query.task != 'question' and not text.strip():
        return QueryPlan(normalized=text, requirements=[Requirement(span=parts[0], operation=query.task)],
                         presentation=presentation)
    if previous and previous.pending == 'event' and len(parts) == 1:
        part = parts[0]
        if re.fullmatch(r'(?:the )?(?:referral|workflow|approval|decision|case agent|document)', part.text):
            req = (Requirement(span=part, field='referral_date') if part.topic == 'referral' else
                   Requirement(span=part, operation='event_date', dimension=part.topic or 'workflow'))
            return QueryPlan(normalized=text, requirements=[req], presentation=presentation)
    items = [item for part in parts for item in classify(part, content, anchor)
             if item.field not in presentation.exclusions]
    if blocked:
        items = [item for item in items if item.dimension not in blocked and
                 not (item.origin == 'unresolved' and privacy_exclusions(item.span.text))]
        if not items:
            # Keep a separately requested non-sensitive field before a trailing restriction.
            head = re.split(r'\b(?:without|except|excluding|but)\b', content, maxsplit=1)
            if len(head) == 2 and head[0].strip():
                for clause in spans(head[0], anchor, focused):
                    items.extend(r for r in classify(clause,head[0],anchor)
                                 if r.field and r.field not in presentation.exclusions)
        if not items:
            items = [Requirement(span=parts[0], origin='unsupported', dimension=limit or 'withheld')]
    if any(item.dimension == 'closure' for item in items):
        items = [item for item in items if item.operation != 'completeness' or item.dimension == 'closure']
    if not items:
        items = [Requirement(span=parts[0], origin='unresolved')]
    if previous and len(previous.event_candidates) > 1:
        # A reference without an explicit event name cannot choose between events in the preceding request.
        items = [Requirement(span=item.span, origin='unresolved') if item.origin != 'unsupported' and item.span.role == 'time' and item.span.contextual
                 and not any(pattern.search(item.span.text) for pattern in (REFERRAL, APPROVAL, PAPERWORK))
                 else item for item in items]
    # A reference to a previously cited document may repeat a single verified field.
    if (len(items) == 1 and items[0].origin == 'unresolved' and anchor and len(anchor.fields) == 1
            and parts[0].contextual and anchor.fields[0] != 'member_id' and re.search(r'\b(?:document|source|same)\b', text)):
        items = [Requirement(span=parts[0], field=anchor.fields[0])]
    clarify = None
    if all(item.origin == 'unresolved' for item in items) and any(
            part.role == 'time' and part.contextual and (part.topic not in EVENT_TOPICS
                 or previous and len(previous.event_candidates) > 1) for part in parts):
        clarify = DATE_CLARIFICATION
    unique = unique_requirements(items)
    return QueryPlan(normalized=text, requirements=unique, presentation=presentation, clarification=clarify,
                     too_many=len(unique) > MAX_REQUIREMENTS, reset_context=bool(reset), focus_topic=focused)


def model_interpret(plan, previous, provider, timings, scope=None):
    open_spans = [item.span for item in plan.requirements[:MAX_REQUIREMENTS] if item.origin == 'unresolved' and item.span.text.strip()]
    started = perf_counter()
    health = provider.health()
    timings['provider_check_ms'] = ms(started)
    metrics = {'calls': 0, 'accepted': 0, 'rejected': 0, 'proposal_count': 0, 'proposed': [], 'decisions': [],
               'cache_hit': False, 'cached_accepted': 0}
    if not health.get('available'):
        return plan, health.get('status', 'model_unavailable'), None, metrics
    schema = SemanticDraft.model_json_schema()
    schema['properties']['items']['maxItems'] = len(open_spans)
    schema['$defs']['Proposal']['properties']['span']['enum'] = [span.index for span in open_spans]
    system = ('Translate only the unresolved request spans into one read-only concept per span. '
              'Return the smallest sufficient plan. Every item must answer its own span. '
              'Distinguish the requested argument from entities mentioned as modifiers. '
              'A topic alone does not request every field. Identify sender versus recipient, and paperwork status versus action. '
              'Broad requests to understand the selected case call for an overview; use packet readiness only when completion or readiness is requested. '
              'Choose only from the eligible concepts for that span. If none express the requested meaning, omit the span. '
              'Omit uncertain, off-topic, clinical, and case-changing requests. '
              'Use recent topics only to resolve references. Do not emit facts or answers.')
    prompt = json.dumps({'request': plan.normalized,
                         'spans': [{'span': span.index, 'text': span.text, 'role': span.role, 'topic': span.topic,
                                    'eligible': [concept for concept in (*FIELD_NAMES, *DESCRIPTIONS)
                                                 if proposal_reason(concept, span, plan.presentation) is None]}
                                   for span in open_spans],
                         'recent': [anchor.model_dump() for anchor in previous.anchors[:2]]
                         if previous and not plan.reset_context and any(span.contextual for span in open_spans) else [],
                         'fields': FIELD_NAMES, 'operations': DESCRIPTIONS}, ensure_ascii=False, separators=(',', ':'))
    cache_key = (POLICY_REVISION, scope, prompt, health.get('model'), health.get('digest'), provider.cpu_only
                 ) if scope and isinstance(provider, Ollama) and health.get('digest') else None
    if cache_key and (saved := PLAN_CACHE.get(cache_key)):
        updated, rejected, accepted, decisions = reconcile(plan, saved)
        metrics.update(cache_hit=True, cached_accepted=accepted, rejected=rejected, decisions=decisions)
        return updated, None, None, metrics
    started = perf_counter()
    completion = None
    metrics['calls'] = 1
    try:
        generate = provider.generate_compact if isinstance(provider, Ollama) else provider.generate
        completion = generate(system, prompt, schema)
        draft = SemanticDraft.model_validate_json(completion.text)
        metrics['proposed'] = [item.model_dump() for item in draft.items]
        metrics['proposal_count'] = len(draft.items)
        updated, metrics['rejected'], metrics['accepted'], metrics['decisions'] = reconcile(plan, draft)
        if cache_key and metrics['accepted'] and not metrics['rejected']:
            PLAN_CACHE.put(cache_key, draft)
        reason = ('model_response_rejected' if metrics['rejected'] and not metrics['accepted'] else
                  'model_unresolved' if not draft.items else None)
        return updated, reason, completion, metrics
    except (ValidationError, InvalidModelResponse):
        return plan, 'model_response_rejected', completion, metrics
    except ModelTimeout:
        return plan, 'model_timeout', completion, metrics
    except ModelUnavailable:
        return plan, 'model_unavailable', completion, metrics
    finally:
        timings['planning_inference_ms'] = ms(started)
