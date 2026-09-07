"""Process-private OpenAI-compatible transport for :class:`RouterLLM`.

The bridge deliberately owns only HTTP translation and lifecycle.  Routing,
fallback, provider configuration, and telemetry remain in the injected router.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, Optional

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage


_JSON_SCHEMA_TYPE_NAMES = {
    "STRING": "string",
    "NUMBER": "number",
    "INTEGER": "integer",
    "BOOLEAN": "boolean",
    "ARRAY": "array",
    "OBJECT": "object",
    "NULL": "null",
}


def _message_from_openai(message: Dict[str, Any]):
    role = message.get("role", "user")
    content = message.get("content", "")
    if role == "system":
        return SystemMessage(content=content)
    if role == "assistant":
        tool_calls = []
        for call in message.get("tool_calls") or []:
            function = call.get("function", {}) if isinstance(call, dict) else {}
            arguments = function.get("arguments", {})
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except json.JSONDecodeError:
                    arguments = {}
            tool_calls.append({
                "id": call.get("id", "") if isinstance(call, dict) else "",
                "name": function.get("name", "") if isinstance(function, dict) else "",
                "args": arguments,
                "type": "tool_call",
            })
        return AIMessage(
            content=content or "",
            tool_calls=tool_calls,
        )
    if role == "tool":
        return ToolMessage(content=content, tool_call_id=message.get("tool_call_id", ""))
    return HumanMessage(content=content)


def _normalize_json_schema_types(value: Any) -> Any:
    if isinstance(value, dict):
        normalized = {}
        for key, item in value.items():
            if key == "type" and isinstance(item, str):
                normalized[key] = _JSON_SCHEMA_TYPE_NAMES.get(item, item)
            elif key == "type" and isinstance(item, list):
                normalized[key] = [
                    _JSON_SCHEMA_TYPE_NAMES.get(entry, entry)
                    if isinstance(entry, str)
                    else _normalize_json_schema_types(entry)
                    for entry in item
                ]
            else:
                normalized[key] = _normalize_json_schema_types(item)
        return normalized
    if isinstance(value, list):
        return [_normalize_json_schema_types(item) for item in value]
    return value


def _normalize_tool_schemas(tools: Any) -> Any:
    if not isinstance(tools, list):
        return tools
    normalized_tools = []
    for tool in tools:
        if not isinstance(tool, dict):
            normalized_tools.append(tool)
            continue
        normalized_tool = dict(tool)
        function = tool.get("function")
        if isinstance(function, dict):
            normalized_function = dict(function)
            parameters = function.get("parameters")
            if isinstance(parameters, (dict, list)):
                normalized_function["parameters"] = _normalize_json_schema_types(parameters)
            normalized_tool["function"] = normalized_function
        normalized_tools.append(normalized_tool)
    return normalized_tools


def _router_kwargs(request: Dict[str, Any]) -> Dict[str, Any]:
    """Forward the provider-neutral completion options supported by RouterLLM."""
    options = {
        key: request[key]
        for key in ("tools", "tool_choice", "temperature", "top_p", "max_tokens", "stop", "response_format")
        if key in request
    }
    if "tools" in options:
        options["tools"] = _normalize_tool_schemas(options["tools"])
    return options


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "model_dump"):
        return _jsonable(value.model_dump())
    if hasattr(value, "dict"):
        return _jsonable(value.dict())
    return value


def _read_field(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _choice_from_response(response: Any) -> Any:
    choices = _read_field(response, "choices", []) or []
    return choices[0] if choices else None


def _usage_from_response(response: Any) -> Optional[Dict[str, int]]:
    usage = _read_field(response, "usage")
    if not usage:
        metadata = _read_field(response, "response_metadata", {}) or {}
        usage = _read_field(metadata, "usage")
    if not usage:
        return None
    prompt = _read_field(usage, "prompt_tokens")
    completion = _read_field(usage, "completion_tokens")
    total = _read_field(usage, "total_tokens")
    result = {}
    if prompt is not None:
        result["prompt_tokens"] = prompt
    if completion is not None:
        result["completion_tokens"] = completion
    if total is not None:
        result["total_tokens"] = total
    if "total_tokens" not in result and prompt is not None and completion is not None:
        result["total_tokens"] = prompt + completion
    return result or None


def _choice_message(response: Any) -> Dict[str, Any]:
    choice = _choice_from_response(response)
    message = _read_field(choice, "message")
    if message is None and _read_field(response, "content") is not None:
        message = response
    message = message or {}
    content = _read_field(message, "content", "")
    result: Dict[str, Any] = {"role": "assistant", "content": content}
    tool_calls = _read_field(message, "tool_calls")
    if tool_calls:
        result["tool_calls"] = _jsonable(tool_calls)
    reasoning = (
        _read_field(message, "reasoning_content")
        or _read_field(message, "reasoning")
        or _read_field(_read_field(message, "additional_kwargs", {}) or {}, "reasoning_content")
    )
    if isinstance(reasoning, str) and reasoning:
        result["reasoning_content"] = reasoning
    return result


def _finish_reason(response: Any, default: str = "stop") -> str:
    reason = _read_field(_choice_from_response(response), "finish_reason", None)
    if reason is None:
        metadata = _read_field(response, "response_metadata", {}) or {}
        reason = _read_field(metadata, "finish_reason", None)
    return reason or default


def _delta_from_chunk(chunk: Any) -> Dict[str, Any]:
    choice = _choice_from_response(chunk)
    delta = _read_field(choice, "delta", {}) or {}
    content = _read_field(delta, "content")
    result: Dict[str, Any] = {}
    if content is not None:
        result["content"] = content
    for name in ("reasoning_content", "reasoning", "thinking"):
        value = _read_field(delta, name)
        if isinstance(value, str) and value:
            # OpenAI-compatible clients conventionally carry this extension
            # under reasoning_content, regardless of the provider's spelling.
            result["reasoning_content"] = result.get("reasoning_content", "") + value
    tool_calls = _read_field(delta, "tool_calls")
    if tool_calls:
        result["tool_calls"] = _jsonable(tool_calls)
    role = _read_field(delta, "role")
    if role:
        result["role"] = role
    return result


class _BridgeHandler(BaseHTTPRequestHandler):
    server: "_BridgeHTTPServer"

    def log_message(self, *_args: Any) -> None:
        return

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status: int, message: str, error_type: str = "invalid_request_error") -> None:
        self._send_json(status, {"error": {"message": message, "type": error_type}})

    def _request_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        value = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(value, dict):
            raise ValueError("Request body must be a JSON object")
        return value

    def do_GET(self) -> None:  # noqa: N802
        if self.path != "/v1/models":
            self._error(HTTPStatus.NOT_FOUND, "Not found")
            return
        self._send_json(HTTPStatus.OK, self.server.bridge.models_payload())

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/v1/chat/completions":
            self._error(HTTPStatus.NOT_FOUND, "Not found")
            return
        try:
            request = self._request_json()
            messages = request.get("messages")
            if not isinstance(messages, list) or not messages:
                raise ValueError("messages must be a non-empty array")
            if not all(isinstance(item, dict) for item in messages):
                raise ValueError("each message must be an object")
            langchain_messages = [_message_from_openai(item) for item in messages]
            if request.get("stream", False):
                self.server.bridge.write_stream(self, langchain_messages, request)
            else:
                response = self.server.bridge.complete(langchain_messages, request)
                self._send_json(HTTPStatus.OK, response)
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
        except Exception as exc:  # provider errors must use OpenAI's error envelope
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc), "server_error")


class _BridgeHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], bridge: "RouterLLMBridge") -> None:
        super().__init__(address, _BridgeHandler)
        self.bridge = bridge


class RouterLLMBridge:
    """Lifecycle wrapper for a loopback OpenAI-compatible RouterLLM endpoint."""

    def __init__(
        self,
        router: Any = None,
        *,
        model: str = "router-maestro",
        router_factory: Optional[Callable[[], Any]] = None,
    ) -> None:
        self._router = router
        self._router_factory = router_factory
        self.model = model
        self._server: Optional[_BridgeHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def base_url(self) -> str:
        if self._server is None:
            raise RuntimeError("RouterLLMBridge is not started")
        return f"http://127.0.0.1:{self._server.server_port}/v1"

    @property
    def harness_base_url(self) -> str:
        """Return the endpoint root expected by the AGY local harness.

        The harness appends ``/v1`` when it calls an OpenAI-compatible model
        endpoint.  ``base_url`` intentionally remains the conventional
        OpenAI client URL (which already includes ``/v1``) for direct callers.
        """
        if self._server is None:
            raise RuntimeError("RouterLLMBridge is not started")
        return f"http://127.0.0.1:{self._server.server_port}"

    def start(self) -> "RouterLLMBridge":
        if self._server is not None:
            return self
        if self._router is None:
            self._router = self._router_factory() if self._router_factory else self._default_router()
        self._server = _BridgeHTTPServer(("127.0.0.1", 0), self)
        self._thread = threading.Thread(target=self._server.serve_forever, name="router-llm-bridge", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        server, thread = self._server, self._thread
        self._server = None
        self._thread = None
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=2)

    def __enter__(self) -> "RouterLLMBridge":
        return self.start()

    def __exit__(self, *_args: Any) -> None:
        self.stop()

    @staticmethod
    def _default_router() -> Any:
        from app.llm.router import RouterLLM

        return RouterLLM()

    def models_payload(self) -> Dict[str, Any]:
        return {
            "object": "list",
            "data": [{"id": self.model, "object": "model", "created": int(time.time()), "owned_by": "router"}],
        }

    def _router_invoke(self, messages: list[Any], request: Dict[str, Any]) -> Any:
        invoke = getattr(self._router, "ainvoke", None)
        if invoke is None:
            raise RuntimeError("Injected router does not implement ainvoke")
        return asyncio.run(invoke(messages, **_router_kwargs(request)))

    def complete(self, messages: list[Any], request: Dict[str, Any]) -> Dict[str, Any]:
        response = self._router_invoke(messages, request)
        response_id = f"chatcmpl-{uuid.uuid4().hex}"
        choice = {
            "index": 0,
            "message": _choice_message(response),
            "finish_reason": _finish_reason(response, "tool_calls" if _choice_message(response).get("tool_calls") else "stop"),
        }
        payload: Dict[str, Any] = {
            "id": response_id,
            "object": "chat.completion",
            "created": int(time.time()),
            "model": request.get("model") or self.model,
            "choices": [choice],
        }
        usage = _usage_from_response(response)
        if usage:
            payload["usage"] = usage
        return payload

    def write_stream(self, handler: _BridgeHandler, messages: list[Any], request: Dict[str, Any]) -> None:
        response_id = f"chatcmpl-{uuid.uuid4().hex}"
        model = request.get("model") or self.model
        handler.send_response(HTTPStatus.OK)
        handler.send_header("Content-Type", "text/event-stream")
        handler.send_header("Cache-Control", "no-cache")
        handler.send_header("Connection", "close")
        handler.end_headers()

        def send(payload: Dict[str, Any]) -> None:
            body = f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")
            handler.wfile.write(body)
            handler.wfile.flush()

        state: Dict[str, Any] = {"finish_reason": None, "usage": None}

        async def consume() -> None:
            stream = self._router.astream_raw(messages, **_router_kwargs(request))
            if hasattr(stream, "__aiter__"):
                async for chunk in stream:
                    payload = self._stream_payload(response_id, model, chunk)
                    state["finish_reason"] = payload["choices"][0].get("finish_reason") or state["finish_reason"]
                    state["usage"] = payload.get("usage") or state["usage"]
                    send(payload)
            else:
                for chunk in stream:
                    payload = self._stream_payload(response_id, model, chunk)
                    state["finish_reason"] = payload["choices"][0].get("finish_reason") or state["finish_reason"]
                    state["usage"] = payload.get("usage") or state["usage"]
                    send(payload)

        try:
            asyncio.run(consume())
        except Exception as exc:
            send({"error": {"message": str(exc), "type": "server_error"}})
            handler.wfile.write(b"data: [DONE]\n\n")
            handler.wfile.flush()
            return
        if not state["finish_reason"]:
            send({
                "id": response_id,
                "object": "chat.completion.chunk",
                "created": int(time.time()),
                "model": model,
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            })
        # Usage is emitted in a final chunk when requested by OpenAI clients.
        if request.get("stream_options", {}).get("include_usage") and state["usage"]:
            send({"id": response_id, "object": "chat.completion.chunk", "created": int(time.time()), "model": model, "choices": [], "usage": state["usage"]})
        handler.wfile.write(b"data: [DONE]\n\n")
        handler.wfile.flush()

    @staticmethod
    def _stream_payload(response_id: str, model: str, chunk: Any) -> Dict[str, Any]:
        choice = _choice_from_response(chunk)
        finish = _read_field(choice, "finish_reason")
        payload: Dict[str, Any] = {
            "id": response_id,
            "object": "chat.completion.chunk",
            "created": int(time.time()),
            "model": model,
            "choices": [{"index": 0, "delta": _delta_from_chunk(chunk), "finish_reason": finish}],
        }
        usage = _usage_from_response(chunk)
        if usage:
            payload["usage"] = usage
        return payload
