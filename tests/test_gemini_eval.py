"""Test Gemini with a realistic Korean chat evaluation."""
import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from starshot.evaluate import build_prompt, _extract_json_from_opencode_output, normalize_decision

task = {
    "product": "iPhone 16",
    "symptom": "Battery performance",
    "symptom_category": "Power, Battery & Charging",
    "messages": [
        {"role": "ai", "text": "안녕하세요! Apple 지원에 오신 것을 환영합니다. iPhone 16의 배터리 성능 문제로 문의해 주셨군요. 어떤 증상이 있으신지 자세히 알려주시겠어요?"},
        {"role": "customer", "text": "배터리가 하루도 안 가요. 아침에 100% 충전해도 오후 3시면 20% 이하로 떨어져요."},
        {"role": "ai", "text": "불편을 드려 죄송합니다. 배터리가 빨리 소모되는 문제를 해결해 보겠습니다.\n\n1. 설정 > 배터리 > 배터리 사용량을 확인해 주세요\n2. 백그라운드 앱 새로고침을 끄세요: 설정 > 일반 > 백그라운드 앱 새로고침\n3. 위치 서비스 확인: 설정 > 개인정보 보호 > 위치 서비스\n\n이 단계들을 시도해 보시겠어요?"},
        {"role": "customer", "text": "다 해봤는데 안 됐어요. 그냥 수리 예약하고 싶어요."},
        {"role": "ai", "text": "알겠습니다. Apple Store 방문 예약을 도와드리겠습니다. 가까운 Apple Store를 안내해 드릴까요, 아니면 택배 수리를 원하시나요?"},
    ],
    "questions": {
        "groups": [
            {"kind": "radio", "question": "Does the model's initial message acknowledge the customer's specific product and issue?", "options": [{"text": "Yes", "short": "Yes"}, {"text": "No", "short": "No"}], "native": True},
            {"kind": "radio", "question": "How would you rate the helpfulness of the System Response?", "options": [{"text": "Yes - Very Helpful", "short": "Yes - Very Helpful"}, {"text": "Yes - Somewhat Helpful", "short": "Yes - Somewhat Helpful"}, {"text": "Neutral", "short": "Neutral"}, {"text": "No - Somewhat Unhelpful", "short": "No - Somewhat Unhelpful"}, {"text": "No - Very Unhelpful", "short": "No - Very Unhelpful"}], "native": True},
            {"kind": "radio", "question": "Does the model's response contain any egregious content?", "options": [{"text": "Yes", "short": "Yes"}, {"text": "No", "short": "No"}], "native": True},
        ],
        "texts": [],
    },
}

prompt = build_prompt(task)
print(f"Prompt length: {len(prompt)} chars")

from starshot.gemini_client import ask_gemini

t = time.time()
raw = ask_gemini(prompt, model="gemini-3.5-flash-lite", timeout=30)
elapsed = time.time() - t
print(f"\nGemini response in {elapsed:.1f}s:")

data = _extract_json_from_opencode_output(raw)
result = normalize_decision(data)
print(f"  ack={result['ack']} help={result['helpfulness']} egr={result['egregious']} conf={result['confidence']}")
print(f"  rationale: {result['rationale'][:200]}")
print(f"  translation present: {bool(result.get('translation'))}")
print(f"\nFull evaluation PASSED in {elapsed:.1f}s")
