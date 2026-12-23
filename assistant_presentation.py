"""Compose presentation projections from verified results and explicit dispositions."""

from itertools import product
import re

import rag
from case_evidence import FIELD_NAMES
from query_plan import count_words


def rows_for(outcome, section):
    req = outcome.requirement
    if req.field:
        if outcome.disposition == 'conflicting':
            return [{'label': FIELD_NAMES[req.field], 'value': value['value'], 'citation': value['citation'],
                     'conflict': True} for group in section['conflicts'] if group['field_id'] == req.field
                    for value in group['values']]
        return [{'label': FIELD_NAMES[req.field], 'value': item['value'], 'citation': item['citation']}
                for item in section['claims']] or [{'label': FIELD_NAMES[req.field], 'value': outcome.message}]
    if req.operation in {'missing', 'inventory'} and section['checklist']:
        forms = section['checklist']['forms']
        relevant = [item for item in forms if (item['status'] != 'Missing' if req.operation == 'inventory'
                                               else item['status'] != 'Present')]
        labels = {'Present': 'On file', 'Review': 'Needs review', 'Missing': 'Missing'}
        return [{'label': item['kind'] + ' form', 'value': labels[item['status']]} for item in relevant] or [
            {'label': 'Document checklist', 'value': outcome.message}]
    if req.operation == 'summarize' and section['claims']:
        return [{'label': FIELD_NAMES[item['field']], 'value': item['value'], 'citation': item['citation']}
                for item in section['claims']]
    return [{'label': 'Case review', 'value': outcome.message}]


def summary_to_length(section, target):
    """Choose among grounded clauses while preserving the referral and essential limits."""
    values = {item['field']: item['value'] for item in section['claims']}
    destination, service = values.get('destination'), values.get('requested_service')
    name = section['case']['name']
    if not destination or not service or section['conflicts'] or section['status'] != 'ok':
        return None
    opening = (section['message'], f'{name} was referred to {destination} for {service}.',
               f'The referral sends {name} to {destination} for {service}.',
               f'The packet records a referral for {name} to {destination} for {service}.')
    optional = []
    if plan := values.get('plan'):
        optional.append(('', f'The plan on file is {plan}.', f'{plan} is the recorded coverage plan.'))
    if office := values.get('referring_office'):
        optional.append(('', f'{office} made the referral.', f'The referral came from {office}.'))
    if date := values.get('referral_date'):
        optional.append(('', f'The referral is dated {date}.', f'The recorded referral date is {date}.'))
    checklist = section['checklist']
    readiness = rag.outstanding_text(checklist) or rag.form_count('complete', checklist)
    closing = (readiness, readiness + ' ' + section['recommendation']['text'])
    for clauses in product(opening, closing, *optional):
        candidate = ' '.join(filter(None, (clauses[0], *clauses[2:], clauses[1])))
        if count_words(candidate) == target:
            return candidate
    return None


def present(result, plan, executed):
    detail = result['presentation']
    style, limit = plan.presentation.style, plan.presentation.limit
    detail['contract'] = plan.presentation.model_dump()
    detail['contract_revision'] = 5
    if plan.presentation.limit_notice:
        detail.update(format_notice=plan.presentation.limit_notice, format_compliant=False)
    why = bool(re.search(r'\bwhy\b', plan.normalized) and any(
        outcome.requirement.field == 'requested_service' for outcome, _ in executed))
    reason_limit = 'The packet does not verify the underlying clinical reason.'
    parts = [section['message'] for _, section in executed]
    if why:
        result['message'] += ' ' + reason_limit
        parts.append(reason_limit)
    if style in {'default', 'detailed'}:
        copied = [result['message']]
        if result['task'] in {'summarize', 'combined'}:
            copied.extend(f'{FIELD_NAMES[claim["field"]]}: {claim["value"]}' for claim in result['claims']
                          if claim['value'].casefold() not in result['message'].casefold())
        if result['task'] == 'summarize':
            copied.extend(item for item in (detail.get('readiness'), (result['recommendation'] or {}).get('text')) if item)
        copied.extend(f'Conflicting {group["field"]}: ' + ' / '.join(value['value'] for value in group['values'])
                      for group in result['conflicts'])
        if detail.get('reason'):
            copied.append(detail['reason'])
        detail['copy_text'] = '\n'.join(copied)
        return
    detail['format'] = style
    if style == 'bare' and len(executed) == 1 and result['status'] == 'ok':
        outcome, section = executed[0]
        if len(section['claims']) == 1 and outcome.requirement.field and not why:
            result['message'] = section['claims'][0]['value']
        elif outcome.requirement.operation == 'missing' and section['checklist']:
            names = [row['kind'] + ' form' for row in section['checklist']['forms'] if row['status'] == 'Missing']
            if names and not any(row['status'] == 'Review' for row in section['checklist']['forms']):
                result['message'] = ', '.join(names)
        elif outcome.requirement.operation == 'identity':
            result['message'] = section['case'][outcome.requirement.dimension]
        elif outcome.requirement.operation == 'form_count' and (count := re.match(r'\d+', section['message'])):
            result['message'] = count[0]
        if result['message'] != outcome.message:
            detail['bare_answer'] = True
            detail['copy_text'] = result['message']
    if style == 'bare' and not detail.get('bare_answer'):
        detail.update(format_compliant=False, format_notice='A bare value cannot safely represent this result.')
    if style in {'table', 'bullets', 'groups'}:
        sections = [(outcome, rows_for(outcome, section)) for outcome, section in executed]
        if style == 'groups':
            labels = {'inventory': 'Available', 'missing': 'Outstanding'}
            detail['answer_groups'] = [{'title': labels.get(outcome.requirement.operation) or
                                      FIELD_NAMES.get(outcome.requirement.field, 'Case review'), 'rows': rows}
                                       for outcome, rows in sections]
        else:
            detail['rows'] = [row for _, rows in sections for row in rows]
        if why:
            detail['format_notice'] = reason_limit
    if result['task'] == 'summarize' and result['checklist']:
        parts += [item for item in (rag.outstanding_text(result['checklist']),
                                   'Conflicting information needs review.' if result['conflicts'] else '',
                                   result['recommendation']['text']) if item]
    if style == 'sentences':
        detail['sentence_limit'] = limit
        parts = [sentence for part in parts for sentence in re.split(r'(?<=[.!?])\s+(?=[A-Z])', part)]
        if limit and len(parts) > limit:
            tail = [part.rstrip('.') for part in parts[limit - 1:]]
            tail = [tail[0], *(part[0].lower() + part[1:] if part.startswith(('The ', 'Request ', 'Review ')) else part
                               for part in tail[1:])]
            parts = parts[:limit - 1] + [', and '.join(tail) + '.']
        result['message'] = ' '.join(parts)
        count = len(re.split(r'(?<=[.!?])\s+(?=[A-Z])', result['message']))
        if limit and count != limit:
            detail.update(format_compliant=False, format_notice=f'The verified answer uses {count} sentences.')
    if style == 'words':
        compact = summary_to_length(result, limit) if result['task'] == 'summarize' and limit else None
        result['message'] = compact or ' '.join(parts)
        detail['visible_word_count'] = count_words(result['message'])
        if limit and detail['visible_word_count'] != limit:
            notice = f'The verified narrative uses {detail["visible_word_count"]} words. I could not safely meet the {limit}-word request.'
            detail['format_notice'] = notice
            detail['format_compliant'] = False
    if not detail.get('bare_answer'):
        if detail.get('rows'):
            copied = [f'{row["label"]}\t{row["value"]}' for row in detail['rows']]
        elif detail.get('answer_groups'):
            copied = [line for group in detail['answer_groups'] for line in (
                group['title'], *(f'{row["label"]}: {row["value"]}' for row in group['rows']))]
        else:
            copied = [result['message']]
        structured = detail.get('rows', []) + [row for group in detail.get('answer_groups', []) for row in group['rows']]
        shown_conflicts = {(row['label'], row['value']) for row in structured if row.get('conflict')}
        if result['conflicts']:
            copied += [f'Conflicting {group["field"]}: ' + ' / '.join(value['value'] for value in group['values'])
                       for group in result['conflicts'] if any((group['field'], value['value']) not in shown_conflicts
                                                               for value in group['values'])]
        if detail.get('format_notice'):
            copied.append(detail['format_notice'])
        detail['copy_text'] = '\n'.join(copied)
