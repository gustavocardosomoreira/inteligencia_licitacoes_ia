"""Deterministic loopback HTTP fixture reused from the validated StopHook probe.

Source: X3/.scratch/opportunities-20261128/stophook/probe.py, 2026-11-28.
Only the model HTTP endpoint is controlled; runtime, hook and receiver stay real.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

def make_server(plan):
    state = {"requests": 0, "paths": [], "plan": plan, "messages": []}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args):
            pass

        def do_GET(self):
            body = json.dumps({"object": "list", "data": [{"id": "mock-local", "object": "model"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            payload = json.loads(raw or b"{}")
            index = state["requests"]
            state["requests"] += 1
            state["paths"].append({"path": self.path, "stream": payload.get("stream"), "model": payload.get("model")})
            state["messages"].append(payload.get("messages", []))
            state.setdefault("schemas", []).append(payload.get("tools", []))
            item = plan[index] if index < len(plan) else plan[-1] if plan[-1] == "HTTP_ERROR" else "unexpected extra request"
            if item == "HTTP_ERROR":
                self.send_error(400, "controlled model error")
                return
            if isinstance(item, tuple):
                call_id, args = item[:2]
                tool_name = item[2] if len(item) > 2 else "registrar_sintese"
                message = {
                    "role": "assistant",
                    "tool_calls": [{
                        "id": call_id,
                        "type": "function",
                        "function": {"name": tool_name, "arguments": json.dumps(args)},
                    }],
                }
                finish_reason = "tool_calls"
            else:
                message = {"role": "assistant", "content": item}
                finish_reason = "stop"

            if payload.get("stream"):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self.end_headers()
                chunks = [{"id": f"chatcmpl-{index}", "object": "chat.completion.chunk", "created": 1, "model": "mock-local", "choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}]}]
                if finish_reason == "tool_calls":
                    call = message["tool_calls"][0]
                    delta = {"tool_calls": [{"index": 0, **call}]}
                else:
                    delta = {"content": message["content"]}
                chunks.append({"id": f"chatcmpl-{index}", "object": "chat.completion.chunk", "created": 1, "model": "mock-local", "choices": [{"index": 0, "delta": delta, "finish_reason": None}]})
                chunks.append({"id": f"chatcmpl-{index}", "object": "chat.completion.chunk", "created": 1, "model": "mock-local", "choices": [{"index": 0, "delta": {}, "finish_reason": finish_reason}]})
                for chunk in chunks:
                    self.wfile.write(("data: " + json.dumps(chunk) + "\n\n").encode())
                    self.wfile.flush()
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
                self.close_connection = True
            else:
                body = json.dumps({
                    "id": f"chatcmpl-{index}", "object": "chat.completion", "created": 1,
                    "model": "mock-local", "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                }).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, state
