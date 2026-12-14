"""Bounded, non-redirecting HTTP reads for the two benchmark services."""
import http.client
import json
import re
import time
import urllib.error
import urllib.request

RESPONSE_LIMIT = 5_000_000


class Failure(Exception):
    """A request that did not succeed. The message never holds a response body, header or key."""

    def __init__(self, message, status=None, resume=False, dead=False):
        super().__init__(message)
        self.status, self.resume = status, resume  # resume: the request may succeed if sent again
        self.dead = dead


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def call(opener, request, timeout):
    """One request, no retry. Returns (status, JSON object) or raises a content-free Failure."""
    try:
        with opener.open(request, timeout=timeout) as response:
            status, raw = response.status, response.read(RESPONSE_LIMIT + 1)
    except urllib.error.HTTPError as error:
        code = error.code
        error.close()  # the body and headers are dropped unread
        raise Failure(f"HTTP {code}", code, resume=code == 429 or code >= 500) from None
    except (OSError, ValueError, http.client.HTTPException):  # a bad status line carries raw server bytes
        raise Failure("no response", resume=True) from None
    try:
        body = json.loads(raw) if len(raw) <= RESPONSE_LIMIT else None
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise Failure("unreadable response", status)
    return status, body


SAFE_TOKEN = re.compile(r"[A-Za-z0-9 _.:/@()-]{1,100}")


def number(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def safe(value):
    """A short identifier from the reply, or "other". Free text from the service never reaches a receipt."""
    if value is None:
        return None
    return value if isinstance(value, str) and SAFE_TOKEN.fullmatch(value) else "other"


def read_reply(body):
    """(text or None, receipt fields) from a chat-completions reply. The fields hold no content."""
    choices = body.get("choices")
    first = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
    message = first.get("message") if isinstance(first.get("message"), dict) else {}
    text = message.get("content") if isinstance(message.get("content"), str) else None
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
    details = usage.get("completion_tokens_details")
    details = details if isinstance(details, dict) else {}
    return text, {"finish_reason": safe(first.get("finish_reason")),
                  "native_finish_reason": safe(first.get("native_finish_reason")),
                  "input_tokens": number(usage.get("prompt_tokens")),
                  "output_tokens": number(usage.get("completion_tokens")),
                  "reasoning_tokens": number(details.get("reasoning_tokens")),
                  "served_model": safe(body.get("model")), "served_provider": safe(body.get("provider")),
                  "error_in_body": "error" in body}


def read_stream(response, watch, every, deadline):
    """(text, receipt fields) from an OpenAI-style event stream. watch(text, chunks) is asked every `every`
    content events and returns a reason to stop reading, or None. The fields hold no content."""
    text, chunks, size, finish, model, usage, cut, done, error = "", 0, 0, None, None, {}, None, False, False
    while cut is None:
        line = response.readline(RESPONSE_LIMIT + 1 - size)
        if not line:
            break
        size += len(line)
        if size > RESPONSE_LIMIT:
            raise Failure("response too large", response.status)
        line = line.strip()
        if not line or line.startswith(b":"):
            continue
        if size > RESPONSE_LIMIT or not line.startswith(b"data:"):
            raise Failure("unreadable response", response.status)
        data = line[5:].strip()
        if data == b"[DONE]":
            done = True
            break
        try:
            event = json.loads(data)
        except ValueError:
            event = None
        if not isinstance(event, dict):
            raise Failure("unreadable response", response.status)
        error = error or "error" in event
        model = event.get("model", model)
        usage = event["usage"] if isinstance(event.get("usage"), dict) else usage
        choices = event.get("choices")
        first = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
        finish = first.get("finish_reason") if first.get("finish_reason") is not None else finish
        delta = first.get("delta") if isinstance(first.get("delta"), dict) else {}
        if isinstance(delta.get("content"), str) and delta["content"]:
            text += delta["content"]
            chunks += 1
            if chunks % every == 0:
                cut = watch(text, chunks) or ("time_limit" if time.monotonic() > deadline else None)
    return text, {"finish_reason": safe(finish), "input_tokens": number(usage.get("prompt_tokens")),
                  "output_tokens": number(usage.get("completion_tokens")), "served_model": safe(model),
                  "error_in_body": error, "stream_chunks": chunks, "stream_cut": cut, "stream_done": done}


def call_stream(opener, request, timeout, watch, every):
    """One streamed request, no retry. Returns (status, text, fields) or raises a content-free Failure."""
    try:
        with opener.open(request, timeout=timeout) as response:
            text, fields = read_stream(response, watch, every, time.monotonic() + timeout)
            return response.status, text, fields
    except urllib.error.HTTPError as error:
        code = error.code
        error.close()  # the body and headers are dropped unread
        raise Failure(f"HTTP {code}", code, resume=code == 429 or code >= 500) from None
    except (OSError, ValueError, http.client.HTTPException):
        raise Failure("no response", resume=True) from None


def opener_for(route):
    return urllib.request.build_opener(NoRedirect, urllib.request.ProxyHandler({}))
