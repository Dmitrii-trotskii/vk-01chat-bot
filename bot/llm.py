# -*- coding: utf-8 -*-
"""
Связь с моделью через Proxy API. Только HTTPS.
Поддерживаются два вида API: openai (как у большинства) и anthropic.
"""
import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

import config
import certs
import security

ALLOWED_LOCAL = ("127.0.0.1", "localhost", "::1")


def _check_url(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "https":
        return True
    if parsed.scheme == "http" and parsed.hostname in ALLOWED_LOCAL:
        return True
    return False


def _post(url, payload, headers, timeout=90):
    if not _check_url(url):
        raise ValueError("Разрешены только защищённые адреса https")
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST")
    request.add_header("Content-Type", "application/json; charset=utf-8")
    request.add_header("Accept", "application/json")
    for key, value in headers.items():
        request.add_header(key, value)
    context = certs.context()
    with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
        body = response.read().decode("utf-8", errors="replace")
    return json.loads(body)


def _to_anthropic(messages):
    system_parts, converted = [], []
    for message in messages:
        role = message.get("role")
        if role == "system":
            system_parts.append(message.get("content") or "")
        elif role == "assistant":
            blocks = []
            if message.get("content"):
                blocks.append({"type": "text", "text": message["content"]})
            for call in message.get("tool_calls") or []:
                function = call.get("function", {})
                try:
                    arguments = json.loads(function.get("arguments") or "{}")
                except json.JSONDecodeError:
                    arguments = {}
                blocks.append({
                    "type": "tool_use",
                    "id": call.get("id"),
                    "name": function.get("name"),
                    "input": arguments,
                })
            converted.append({"role": "assistant", "content": blocks or [{"type": "text", "text": "…"}]})
        elif role == "tool":
            converted.append({
                "role": "user",
                "content": [{
                    "type": "tool_result",
                    "tool_use_id": message.get("tool_call_id"),
                    "content": message.get("content") or "",
                }],
            })
        else:
            converted.append({"role": "user", "content": message.get("content") or ""})
    return "\n\n".join(system_parts), converted


def _openai_tools(tools):
    return tools or None


def _anthropic_tools(tools):
    result = []
    for tool in tools or []:
        function = tool.get("function", {})
        result.append({
            "name": function.get("name"),
            "description": function.get("description", ""),
            "input_schema": function.get("parameters", {"type": "object", "properties": {}}),
        })
    return result


def ask(messages, tools=None):
    """Возвращает {'text': str, 'tool_calls': [...], 'error': str}."""
    provider = (getattr(config, "PROVIDER", "openai") or "openai").lower()
    base = (getattr(config, "PROXY_BASE_URL", "") or "").rstrip("/")
    key = getattr(config, "PROXY_API_KEY", "")
    model = getattr(config, "LLM_MODEL", "")

    if not key:
        return {"text": "", "tool_calls": [], "error": "no_key"}
    if not base:
        return {"text": "", "tool_calls": [], "error": "no_url"}

    if provider == "anthropic":
        system_text, converted = _to_anthropic(messages)
        url = base + "/messages"
        payload = {
            "model": model,
            "max_tokens": int(getattr(config, "MAX_TOKENS", 600)),
            "system": system_text,
            "messages": converted,
        }
        temperature = getattr(config, "TEMPERATURE", 0.7)
        if temperature is not None:
            payload["temperature"] = float(temperature)
        if tools:
            payload["tools"] = _anthropic_tools(tools)
        headers = {
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
        }
    else:
        url = base + "/chat/completions"
        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": int(getattr(config, "MAX_TOKENS", 600)),
        }
        temperature = getattr(config, "TEMPERATURE", 0.7)
        if temperature is not None:
            payload["temperature"] = float(temperature)
        if tools:
            payload["tools"] = _openai_tools(tools)
            payload["tool_choice"] = "auto"
        headers = {"Authorization": "Bearer " + key}

    last_error = ""
    for attempt in range(3):
        try:
            data = _post(url, payload, headers)
            break
        except urllib.error.HTTPError as error:
            detail = ""
            try:
                detail = error.read().decode("utf-8", errors="replace")[:300]
            except Exception:  # noqa: BLE001
                detail = ""
            last_error = "http_{} {}".format(error.code, security.mask_text(detail))
            if error.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(2 + attempt * 3)
                continue
            return {"text": "", "tool_calls": [], "error": last_error}
        except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as error:
            last_error = security.mask_text(str(error))[:200]
            if attempt < 2:
                time.sleep(2 + attempt * 3)
                continue
            return {"text": "", "tool_calls": [], "error": last_error}
    else:
        return {"text": "", "tool_calls": [], "error": last_error}

    try:
        if provider == "anthropic":
            text_parts, calls = [], []
            for block in data.get("content", []):
                if block.get("type") == "text":
                    text_parts.append(block.get("text", ""))
                elif block.get("type") == "tool_use":
                    calls.append({
                        "id": block.get("id"),
                        "type": "function",
                        "function": {
                            "name": block.get("name"),
                            "arguments": json.dumps(block.get("input", {}), ensure_ascii=False),
                        },
                    })
            return {"text": "".join(text_parts).strip(), "tool_calls": calls, "error": ""}

        message = (data.get("choices") or [{}])[0].get("message", {})
        calls = []
        for call in message.get("tool_calls") or []:
            calls.append({
                "id": call.get("id"),
                "type": "function",
                "function": {
                    "name": (call.get("function") or {}).get("name"),
                    "arguments": (call.get("function") or {}).get("arguments") or "{}",
                },
            })
        return {"text": (message.get("content") or "").strip(), "tool_calls": calls, "error": ""}
    except (AttributeError, IndexError, TypeError) as error:
        return {"text": "", "tool_calls": [], "error": "bad_response {}".format(type(error).__name__)}


def health_check():
    """Проверка ключа без расхода токенов: короткий запрос."""
    result = ask([{"role": "user", "content": "ответь одним словом: работает"}], None)
    if result.get("error"):
        return False, result["error"]
    return True, (result.get("text") or "")[:60]
