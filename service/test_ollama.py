import json

import requests

OLLAMA_BASE_URL = "http://127.0.0.1:11434"
MODEL_NAME = "gemma4:e2b"
OLLAMA_TIMEOUT_SECONDS = 180


def test_tags() -> None:
    response = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=20)
    response.raise_for_status()
    payload = response.json()
    print("== /api/tags ==")
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def test_chat() -> None:
    input_payload = {
        "intakeType": "inventory_intake",
        "currentTime": "2026-04-12T09:30:00+08:00",
        "text": "Whole milk, one box, 250ml, produced on 2026-04-10, shelf life 7 days",
        "requestID": "req_001",
    }
    request_body = {
        "model": MODEL_NAME,
        "stream": False,
        "messages": [
            {
                "role": "system",
                "content": "Return exactly one JSON object and no explanation.",
            },
            {"role": "user", "content": json.dumps(input_payload, ensure_ascii=False)},
        ],
    }
    response = requests.post(
        f"{OLLAMA_BASE_URL}/api/chat",
        json=request_body,
        timeout=OLLAMA_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    payload = response.json()
    print("\n== /api/chat ==")
    print(payload.get("message", {}).get("content", ""))


if __name__ == "__main__":
    test_tags()
    test_chat()
