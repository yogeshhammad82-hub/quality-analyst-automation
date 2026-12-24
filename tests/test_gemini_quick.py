"""Quick test: verify Gemini API key works and measure latency."""
import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from starshot.gemini_client import ask_gemini

t = time.time()
r = ask_gemini(
    'Reply with ONLY this JSON, no other text: {"test": true, "model": "gemini"}',
    model="gemini-3.5-flash-lite",
    timeout=15,
)
elapsed = time.time() - t
print(f"Response in {elapsed:.1f}s:")
print(r)
print(f"\nGemini API working: YES" if "test" in r else "\nGemini API working: FAILED")
