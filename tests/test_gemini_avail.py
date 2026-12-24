import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from starshot.gemini_client import is_available, _get_api_key
key = _get_api_key()
print(f"API key found: {bool(key)} (len={len(key)})")
print(f"is_available: {is_available()}")
