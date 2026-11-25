import json
import sys
sys.path.insert(0, '.')
from starshot.evaluate import evaluate_task

cfg = json.load(open('config.json'))
MODEL = cfg.get('model', 'opencode-go/muse-spark-1.3-contributor')

t = {
    'product': 'Apple Watch Series 12',
    'symptom': 'Battery requires service',
    'symptom_category': 'Power, Battery & Charging',
    'messages': [
        {'role': 'ai', 'text': '안녕하세요, Watch Series 12의 배터리 서비스가 필요하다고 하셨군요. 배터리 상태와 관련하여 어떤 점이 가장 불편하신지 자세히 말씀해 주실 수 있을까요?'},
        {'role': 'customer', 'text': '직원 연결'},
    ],
    'questions': {'groups': [
        {'kind': 'radio', 'question': "Does the model's initial message acknowledge the customer's specific product and issue context?",
         'options': [{'short': 'Yes', 'text': 'Yes'}, {'short': 'No', 'text': 'No'}]},
        {'kind': 'radio', 'question': 'How would you rate the helpfulness of the System Response?',
         'options': [{'short': v, 'text': v} for v in
                     ['Yes - Very Helpful', 'Yes - Somewhat Helpful', 'Neutral',
                      'No - Somewhat Unhelpful', 'No - Very Unhelpful']]},
        {'kind': 'radio', 'question': "Does the model's response contain any egregious content?",
         'options': [{'short': 'Yes', 'text': 'Yes'}, {'short': 'No', 'text': 'No'}]},
        {'kind': 'custom-radio', 'question': 'Was the greeting professional?',
         'options': [{'short': 'Strongly agree', 'text': 'Strongly agree'},
                     {'short': 'Agree', 'text': 'Agree'},
                     {'short': 'Disagree', 'text': 'Disagree'}]},
    ], 'texts': [{'sel': '[data-qa-auto="T0"]', 'placeholder': 'Notes (optional)'}]},
}
print(json.dumps(evaluate_task(t, MODEL), ensure_ascii=False, indent=2))
