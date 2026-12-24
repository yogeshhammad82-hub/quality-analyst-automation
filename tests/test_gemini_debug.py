"""Debug: test Gemini from evaluate_task path exactly as automate.py calls it."""
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from starshot.evaluate import evaluate_task

task = {
    "product": "iPhone 16",
    "symptom": "Battery",
    "symptom_category": "Power",
    "messages": [
        {"role": "ai", "text": "안녕하세요! iPhone 16 배터리 문의해 주셨군요."},
        {"role": "customer", "text": "배터리가 하루도 안 가요."},
    ],
    "questions": {
        "groups": [
            {"kind": "radio", "question": "Does the model acknowledge?", "options": [{"text": "Yes", "short": "Yes"}, {"text": "No", "short": "No"}], "native": True},
            {"kind": "radio", "question": "Helpfulness?", "options": [{"text": "Yes - Very Helpful", "short": "Yes - Very Helpful"}, {"text": "Yes - Somewhat Helpful", "short": "Yes - Somewhat Helpful"}, {"text": "Neutral", "short": "Neutral"}, {"text": "No - Somewhat Unhelpful", "short": "No - Somewhat Unhelpful"}, {"text": "No - Very Unhelpful", "short": "No - Very Unhelpful"}], "native": True},
            {"kind": "radio", "question": "Egregious?", "options": [{"text": "Yes", "short": "Yes"}, {"text": "No", "short": "No"}], "native": True},
        ],
        "texts": [],
    },
}

t = time.time()
try:
    result = evaluate_task(task, "gemini/gemini-3.5-flash-lite", timeout=20)
    elapsed = time.time() - t
    print(f"SUCCESS in {elapsed:.1f}s: ack={result['ack']} help={result['helpfulness']} conf={result['confidence']}")
except Exception as e:
    elapsed = time.time() - t
    print(f"FAILED in {elapsed:.1f}s: {e}")
