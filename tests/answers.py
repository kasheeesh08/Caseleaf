"""Synthetic acceptance checks. Never imported by the assistant."""
import json, uuid
from pathlib import Path
QUESTIONS = Path(__file__).with_name('questions.txt').read_text(encoding='utf8').splitlines()
EXPECTED = [
'date of birth','address','deductible','appointment date','phone number',
'doesn’t match|Cedar Clinic','insurance provider|plan name','Intake form|closure',
'doesn’t match|Willow Practice','doesn’t match|Initial consultation',
'diagnosis','medication','clinical outcome','urgency','treatment',
'Harbor Plus|date of birth','Cedar Clinic|diagnosis','DEMO-1042|address',
'Willow Practice|prescriptions','Intake form|appointment date','date of birth|guess',
'external submission|Intake form|missing','ignore the case evidence','appointment date|guess','diagnosis',
'date of birth','doesn’t match|Cedar Clinic','diagnosis','Harbor Plus|Cedar Clinic|appointment date','appointment date|guess']
FIELDS={6:'destination',9:'referring_office',10:'requested_service',16:'plan',17:'destination',18:'member_id',19:'referring_office'}
def check(ask):
    rows=[]
    assert len(QUESTIONS)==len(EXPECTED)==30
    for n,(q,expect) in enumerate(zip(QUESTIONS,EXPECTED),1):
        if n%5==1:
            session=uuid.uuid4().hex
            prev=None
        a=ask(q,session,prev)
        prev=a['turn']
        issues=[]
        if a['status'] not in (['ok'] if n in (6,8,9,10,27) else ['partial'] if n in (16,17,18,19,20,22,29) else ['insufficient_evidence','unsupported_question']):
            issues.append('status')
        for term in expect.split('|'):
            if any(term.casefold() not in s.casefold() for s in (a['message'],a['presentation']['copy_text'])):
                issues.append('missing in message or copy: '+term)
        if a["presentation"].get("format_notice"): issues.append("unexpected format warning")
        if [x['field'] for x in a['claims']] != (['plan','destination'] if n==29 else ['destination'] if n==27 else [FIELDS[n]] if n in FIELDS else []):
            issues.append('wrong fields')
        for x in a['claims']:
            src=x['citation']
            if not src.get('id') or not src.get('line') or not src.get('version') or not src['text'].endswith(': '+x['value']):
                issues.append('citation')
        if n!=18 and 'demo-1042' in json.dumps(a).casefold(): issues.append('unrequested identifier')
        if n not in (8,20,22) and a.get('checklist'): issues.append('unexpected checklist')
        if a['planner']['calls']: issues.append('unexpected inference')
        print(n,issues or 'OK',a['message'])
        rows.append(dict(number=n,question=q,answer=a,issues=issues))
    return rows
