import sys, json
sys.path.insert(0, '.')
from starshot.evaluate import evaluate_task

cfg = json.load(open('config.json'))
HELP = ['Yes - Very Helpful', 'Yes - Somewhat Helpful', 'Neutral',
        'No - Somewhat Unhelpful', 'No - Very Unhelpful']
t = {
    'product': 'iPhone 18', 'symptom': 'Slow touch',
    'symptom_category': 'Device Performance',
    'messages': [
        {'role': 'ai', 'text': 'How can I help you today?'},
        {'role': 'customer', 'text': '터치가 느려요'},
        {'role': 'ai', 'text': '일련번호를 알려주세요'},
        {'role': 'customer', 'text': '상담원연결'},
    ],
    'questions': {'groups': [
        {'kind': 'radio', 'question': 'Does the model acknowledge?',
         'options': [{'short': 'Yes', 'text': 'Yes'}, {'short': 'No', 'text': 'No'}]},
        {'kind': 'radio', 'question': 'How would you rate the helpfulness?',
         'options': [{'short': v, 'text': v} for v in HELP]},
        {'kind': 'radio', 'question': 'Egregious?',
         'options': [{'short': 'Yes', 'text': 'Yes'}, {'short': 'No', 'text': 'No'}]},
    ], 'texts': []},
}
d = evaluate_task(t, cfg['model'])
print('helpfulness:', d['helpfulness'], '| conf:', d['confidence'])
print('justification:', d['justification'])
assert d['helpfulness'] in ('Neutral', 'No - Somewhat Unhelpful', 'No - Very Unhelpful'), d
assert len(d['justification']) > 120, 'model must write a justification paragraph'
print('MODEL WRITES JUSTIFICATION PARAGRAPH: OK')
