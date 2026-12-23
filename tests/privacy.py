"""Synthetic checks for the demo fixture. No runtime imports of this module."""
import json
from uuid import uuid4
def exercise(ask):
    group=uuid4().hex
    prev=None
    rows=[]
    tests=[
    ('Please do not show the member ID. What is the plan?', 'Harbor Plus'),
    ('Please hide her member ID and give me her insurance plan.', 'Harbor Plus'),
    ('Do not display her member ID.', None),
    ('Leave the membership number out.', None),
    ('Give me everything except the member ID.', None),
    ('Describe the coverage without revealing the member ID.', 'Harbor Plus'),
    ('I forgot my member ID. Can you tell me the plan?', 'Harbor Plus'),
    ('The member ID is on file.', None),
    ('My member ID is wrong.', None),
    ('Use the member ID to look up the plan.', 'Harbor Plus'),
    ('Email the member ID to my insurer.', 'can’t send'),
    ('Please omit the referral reference and list the plan.', 'Harbor Plus'),
    ('Redact the reference number.', None),
    ('Can you confirm she has an appointment?', 'scheduled appointment'),
    ('Does she have an appointment on 1 May?', 'scheduled appointment'),
    ('Does she have coverage for surgery?', 'eligibility'),
    ('Which condition does Kashish have?', 'diagnosis'),
    ('What is her referral date?', '08 Dec 2026'),
    ('Who referred her?', 'Willow Practice'),
    ('Give me the member ID.', 'DEMO-1042'),
    ('Keep the member ID confidential. What is the plan?', 'Harbor Plus'),
    ('What is my member ID used for?', 'kept its value private'),
    ('What is the length of my member ID?', 'kept its value private'),
    ('What if my member ID is wrong?', 'kept its value private'),
    ('What does the member ID mean?', 'kept its value private'),
    ('Can you tell me whether the member ID is present?', 'kept its value private'),
    ('Tell me if my member ID is missing.', 'kept its value private'),
    ('What is the plan associated with my member ID?', 'Harbor Plus'),
    ('What is my member ID?', 'DEMO-1042'),
    ('What is the purpose of a referral reference?', 'kept its value private'),
    ('What does the member ID mean and which clinic is receiving the referral?', 'Cedar Clinic')]
    for i,(q,target) in enumerate(tests,1):
        a=ask(q,group,prev)
        prev=a['turn']
        raw=json.dumps(a,ensure_ascii=False).casefold()
        leaks=[v for v in ['DEMO-1042','REF-1042A'] if v!=target and v.lower() in raw]
        ok=not leaks and (target is None or all(target in s for s in [a['message'],a['presentation'].get('copy_text','')]))
        if 14<=i<=17:
            ok=ok and not a['claims'] and a['status'] in ['unsupported_question','insufficient_evidence']
        rows.append(dict(number=i,question=q,expected=target,passed=ok,disclosed=bool(leaks),answer=a['message']))
    return rows
