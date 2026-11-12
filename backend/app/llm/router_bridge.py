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

from app.llm.reasoning import displayable_reasoning_parts


_JSON_SCHEMA_TYPE_NAMES = {
    "STRING": "string",
    "NUMBER": "number",
    "INTEGER": "integer",
    "BOOLEAN": "boolean",
    "ARRAY": "array",
    "OBJECT": "object",
    "NULL": "null",
}


def _is_client_disconnect_error(exc: BaseException) -> bool:
    if isinstance(exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
        return True
    return isinstance(exc, OSError) and getattr(exc, "winerror", None) in (10053, 10054)


def _message_from_openai(message: Dict[str, Any]):
    role = message.get("role", "user")
    content = message.get("content", "")
    if role == "system":
        return SystemMessage(content=content)
    if role == "assistant":
        additional_kwargs: Dict[str, Any] = {}
        raw_tool_calls = message.get("tool_calls") or []
        if raw_tool_calls:
            additional_kwargs["tool_calls"] = raw_tool_calls
        if message.get("reasoning_details") is not None:
            additional_kwargs["reasoning_details"] = message["reasoning_details"]
        for name in ("reasoning_content", "reasoning", "thinking"):
            value = message.get(name)
            if isinstance(value, str) and value:
                additional_kwargs[name] = value
        tool_calls = []
        for call in raw_tool_calls:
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
            additional_kwargs=additional_kwargs,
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
        for key in ("tools", "tool_choice", "temperature", "top_p", "max_tokens", "stop", "response_format", "reasoning")
        if key in request
    }
    if "tools" in options:
        options["tools"] = _normalize_tool_schemas(options["tools"])
    return options


def _is_agy_compaction_request(messages: list[Any]) -> bool:
    """Identify AGY's internal continuation-summary model call.

    The summary itself must still flow back to AGY, but its provider reasoning is
    internal runtime work and must not be projected as user-turn Thought events.
    """
    for message in reversed(messages[-4:]):
        content = _read_field(message, "content", "")
        if not isinstance(content, str):
            continue
        if (
            "Write a continuation summary" in content
            and ("You have been working" in content or "context compaction" in content)
        ):
            return True
    return False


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
    additional = _read_field(message, "additional_kwargs", {}) or {}
    reasoning_parts = displayable_reasoning_parts(message)
    if not reasoning_parts:
        reasoning_parts = displayable_reasoning_parts(additional)
    if reasoning_parts:
        result["reasoning_content"] = "".join(reasoning_parts)
    reasoning_details = _read_field(message, "reasoning_details")
    if reasoning_details is None:
        reasoning_details = _read_field(additional, "reasoning_details")
    if reasoning_details is not None:
        result["reasoning_details"] = _jsonable(reasoning_details)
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
    reasoning_parts = displayable_reasoning_parts(delta)
    if reasoning_parts:
        # AGY's OpenAI-compatible harness consumes the flattened visible
        # reasoning channel while structured blocks remain available for
        # provider continuation.
        result["reasoning_content"] = "".join(reasoning_parts)
    reasoning_details = _read_field(delta, "reasoning_details")
    if reasoning_details is not None:
        result["reasoning_details"] = _jsonable(reasoning_details)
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

    def handle(self) -> None:
        try:
            super().handle()
        except Exception as exc:
            if _is_client_disconnect_error(exc):
                self.close_connection = True
                return
            raise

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
            messages = self.server.bridge.prepare_continuation_messages(messages)
            langchain_messages = [_message_from_openai(item) for item in messages]
            if request.get("stream", False):
                self.server.bridge.write_stream(self, langchain_messages, request)
            else:
                response = self.server.bridge.complete(langchain_messages, request)
                self._send_json(HTTPStatus.OK, response)
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
        except Exception as exc:  # provider errors must use OpenAI's error envelope
            if _is_client_disconnect_error(exc):
                self.close_connection = True
                return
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
        self._reasoning_lock = threading.Lock()
        self._reasoning_calls: list[Dict[str, Any]] = []
        self._reasoning_details_by_tool_call: Dict[str, list[Any]] = {}
        self._tool_reasoning_history: list[list[Any]] = []
        self._reasoning_listener_loop: Optional[asyncio.AbstractEventLoop] = None
        self._reasoning_listener: Optional[Callable[[str, str], None]] = None
        self._reasoning_listener_generation = 0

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
        self.clear_reasoning_listener()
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

    def set_reasoning_listener(
        self,
        listener: Callable[[str, str], None],
        *,
        loop: Optional[asyncio.AbstractEventLoop] = None,
    ) -> None:
        """Receive provider-visible reasoning deltas on the caller event loop.

        AGY 0.1.x's local OpenAI harness drops provider extension fields such
        as ``reasoning_content`` before they can become native ``Thought``
        chunks.  The bridge already sees those deltas in real time, so expose
        a process-private listener that lets the runtime adapt them back into
        the existing AGY Thought primitive without widening the public agent
        contract.  ``call_key`` identifies one provider model call so the
        runtime can avoid replaying the same reasoning again at a later
        tool/text boundary.
        """
        target_loop = loop or asyncio.get_running_loop()
        with self._reasoning_lock:
            self._reasoning_listener_generation += 1
            self._reasoning_listener_loop = target_loop
            self._reasoning_listener = listener

    def clear_reasoning_listener(self) -> None:
        with self._reasoning_lock:
            self._reasoning_listener_generation += 1
            self._reasoning_listener_loop = None
            self._reasoning_listener = None

    def _publish_reasoning_delta(self, call_key: str, text: str) -> None:
        if not isinstance(text, str) or not text:
            return
        with self._reasoning_lock:
            loop = self._reasoning_listener_loop
            listener = self._reasoning_listener
            generation = self._reasoning_listener_generation
        if loop is None or listener is None or loop.is_closed():
            return

        def deliver_if_current() -> None:
            with self._reasoning_lock:
                is_current = (
                    generation == self._reasoning_listener_generation
                    and listener is self._reasoning_listener
                    and loop is self._reasoning_listener_loop
                )
            if is_current:
                listener(call_key, text)

        try:
            loop.call_soon_threadsafe(deliver_if_current)
        except RuntimeError:
            # The owning turn may have been cancelled while the provider
            # thread was flushing its last SSE frame.
            return

    def prepare_continuation_messages(
        self, messages: list[Dict[str, Any]]
    ) -> list[Dict[str, Any]]:
        """Restore private reasoning blocks dropped by AGY's local OpenAI harness.

        OpenRouter requires structured reasoning details to be round-tripped
        with an assistant tool call. AGY 0.1.x keeps the standard OpenAI tool
        message shape but discards provider extension fields, so the bridge
        restores only details captured from that exact tool call id.
        """
        prepared: list[Dict[str, Any]] = []
        with self._reasoning_lock:
            cached = dict(self._reasoning_details_by_tool_call)
            history = [list(details) for details in self._tool_reasoning_history]
        tool_history_index = 0
        for message in messages:
            item = dict(message)
            if item.get("role") == "assistant" and item.get("reasoning_details") is None:
                details: list[Any] = []
                seen: set[str] = set()
                for call in item.get("tool_calls") or []:
                    if not isinstance(call, dict):
                        continue
                    call_id = call.get("id")
                    if not isinstance(call_id, str) or not call_id:
                        continue
                    for detail in cached.get(call_id, []):
                        key = json.dumps(_jsonable(detail), ensure_ascii=False, sort_keys=True)
                        if key in seen:
                            continue
                        seen.add(key)
                        details.append(_jsonable(detail))
                if details:
                    item["reasoning_details"] = details
                elif (
                    not item.get("content")
                    and tool_history_index < len(history)
                ):
                    # AGY 0.1.x rewrites the prior assistant tool-call message
                    # to an empty assistant placeholder and may replace its id.
                    # Request order still preserves the model-call boundary.
                    item["reasoning_details"] = [
                        _jsonable(detail) for detail in history[tool_history_index]
                    ]
                    tool_history_index += 1
            prepared.append(item)
        return prepared

    def reasoning_trace(self) -> list[Dict[str, Any]]:
        """Return the provider-visible reasoning chronology without private blocks."""
        with self._reasoning_lock:
            return [
                {
                    "call_key": item["call_key"],
                    "reasoning": list(item["reasoning"]),
                    "tool_call_ids": list(item["tool_call_ids"]),
                }
                for item in self._reasoning_calls
            ]

    def _record_reasoning_call(
        self,
        *,
        call_key: str,
        reasoning: list[str],
        reasoning_details: list[Any],
        tool_call_ids: list[str],
    ) -> None:
        visible = [text for text in reasoning if isinstance(text, str) and text]
        ids = [call_id for call_id in tool_call_ids if isinstance(call_id, str) and call_id]
        private_details: list[Any] = []
        private_seen: set[str] = set()
        for detail in reasoning_details:
            normalized = _jsonable(detail)
            key = json.dumps(normalized, ensure_ascii=False, sort_keys=True)
            if key in private_seen:
                continue
            private_seen.add(key)
            private_details.append(normalized)
        with self._reasoning_lock:
            self._reasoning_calls.append({
                "call_key": call_key,
                "reasoning": visible,
                "tool_call_ids": ids,
            })
            if private_details:
                for call_id in ids:
                    self._reasoning_details_by_tool_call[call_id] = private_details
                if ids:
                    self._tool_reasoning_history.append(private_details)

    def _router_invoke(self, messages: list[Any], request: Dict[str, Any]) -> Any:
        invoke = getattr(self._router, "ainvoke", None)
        if invoke is None:
            raise RuntimeError("Injected router does not implement ainvoke")
        return asyncio.run(invoke(messages, **_router_kwargs(request)))

    def complete(self, messages: list[Any], request: Dict[str, Any]) -> Dict[str, Any]:
        call_key = uuid.uuid4().hex
        response = self._router_invoke(messages, request)
        message = _choice_message(response)
        visible_reasoning = message.get("reasoning_content")
        self._record_reasoning_call(
            call_key=call_key,
            reasoning=(
                [visible_reasoning]
                if isinstance(visible_reasoning, str) and visible_reasoning
                else []
            ),
            reasoning_details=message.get("reasoning_details") or [],
            tool_call_ids=[
                call.get("id", "")
                for call in message.get("tool_calls") or []
                if isinstance(call, dict)
            ],
        )
        response_id = f"chatcmpl-{uuid.uuid4().hex}"
        choice = {
            "index": 0,
            "message": message,
            "finish_reason": _finish_reason(response, "tool_calls" if message.get("tool_calls") else "stop"),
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
        call_key = uuid.uuid4().hex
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

        state: Dict[str, Any] = {
            "finish_reason": None,
            "usage": None,
            "reasoning": [],
            "reasoning_details": [],
            "tool_call_ids": [],
        }
        publish_reasoning = not _is_agy_compaction_request(messages)

        def process_chunk(chunk: Any) -> None:
            payload = self._stream_payload(response_id, model, chunk)
            delta = payload["choices"][0]["delta"]
            visible_reasoning = delta.get("reasoning_content")
            if isinstance(visible_reasoning, str) and visible_reasoning:
                state["reasoning"].append(visible_reasoning)
                if publish_reasoning:
                    self._publish_reasoning_delta(call_key, visible_reasoning)
            details = delta.get("reasoning_details")
            if isinstance(details, list):
                state["reasoning_details"].extend(details)
            for call in delta.get("tool_calls") or []:
                if isinstance(call, dict) and isinstance(call.get("id"), str) and call["id"]:
                    state["tool_call_ids"].append(call["id"])
            state["finish_reason"] = (
                payload["choices"][0].get("finish_reason") or state["finish_reason"]
            )
            state["usage"] = payload.get("usage") or state["usage"]
            send(payload)

        async def consume() -> None:
            stream = self._router.astream_raw(messages, **_router_kwargs(request))
            if hasattr(stream, "__aiter__"):
                async for chunk in stream:
                    process_chunk(chunk)
            else:
                for chunk in stream:
                    process_chunk(chunk)

        try:
            asyncio.run(consume())
        except Exception as exc:
            if _is_client_disconnect_error(exc):
                handler.close_connection = True
                return
            send({"error": {"message": str(exc), "type": "server_error"}})
            handler.wfile.write(b"data: [DONE]\n\n")
            handler.wfile.flush()
            return
        try:
            self._record_reasoning_call(
                call_key=call_key,
                reasoning=state["reasoning"],
                reasoning_details=state["reasoning_details"],
                tool_call_ids=state["tool_call_ids"],
            )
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
        except Exception as exc:
            if _is_client_disconnect_error(exc):
                handler.close_connection = True
                return
            raise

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
