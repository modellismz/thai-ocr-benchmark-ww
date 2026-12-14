"""Gemini Developer API. Never transmit the API key in the URL."""
import base64
import json
from urllib.request import Request

from . import live_http as http

MODEL = "gemini-3.5-flash-lite"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"


def generate(image, key, prompt, limit, timeout):
    parts = [{"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(image).decode()}},
             {"text": prompt}]
    data = {"contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": limit,
                                 "thinkingConfig": {"thinkingLevel": "minimal"}}}
    request = Request(URL, json.dumps(data).encode(),
                      headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    status, body = http.call(http.opener_for("google"), request, timeout)
    candidates = body.get("candidates") or [{}]
    first = candidates[0]
    parts = first.get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    finish = first.get("finishReason")
    if body.get("promptFeedback", {}).get("blockReason") or finish in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT"):
        finish = "content_filter"
    usage = body.get("usageMetadata", {})
    result = {"model": "google/" + str(body.get("modelVersion")), "provider": "Google",
              "choices": [{"message": {"content": text}, "finish_reason": "stop" if finish == "STOP" else finish}],
              "usage": {"prompt_tokens": usage.get("promptTokenCount"), "completion_tokens": usage.get("candidatesTokenCount")}}
    if "error" in body:
        result["error"] = body["error"]
    return status, result
