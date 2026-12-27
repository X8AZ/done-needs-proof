"""A stand-in for a model: answers every request with the next line of a script (the last one repeats). Speaks both APIs."""
import json, sys, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
port, script, record = int(sys.argv[1]), json.load(open(sys.argv[2])), sys.argv[3]
n = [0]
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = json.dumps({"object": "list", "data": [{"id": "fake", "object": "model", "context_length": 200000, "max_model_len": 200000}], "models": []}).encode()
        self.send_response(200); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("content-length") or 0))
        open(record, "ab").write(self.path.encode() + b" " + raw + b"\n")
        try: q = json.loads(raw)
        except Exception: q = {}
        chat = "chat/completions" in self.path
        if chat and not q.get("tools"): step = {"say": "title"}
        else:
            step = script[min(n[0], len(script) - 1)]; n[0] += 1
        ev = []
        if chat:
            msg = {"role": "assistant", "content": step.get("say")}
            if "tool" in step: msg["tool_calls"] = [{"index": 0, "id": f"c{n[0]}", "type": "function", "function": {"name": step["tool"], "arguments": json.dumps(step["args"])}}]
            fin = "tool_calls" if "tool" in step else "stop"
            base = {"id": "x", "created": 1, "model": "fake"}
            use = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
            if q.get("stream"):
                out = "".join("data: " + json.dumps(e) + "\n\n" for e in [
                    {**base, "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": msg, "finish_reason": None}]},
                    {**base, "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": fin}], "usage": use}]) + "data: [DONE]\n\n"
                ct = "text/event-stream"
            else:
                out = json.dumps({**base, "object": "chat.completion", "choices": [{"index": 0, "message": msg, "finish_reason": fin}], "usage": use}); ct = "application/json"
        else:
            item = {"type": "message", "role": "assistant", "id": f"m{n[0]}", "content": [{"type": "output_text", "text": step.get("say", "")}]}
            if "tool" in step: item = {"type": "function_call", "call_id": f"c{n[0]}", "name": step["tool"], "arguments": json.dumps(step["args"])}
            evs = [{"type": "response.created", "response": {"id": "r"}}, {"type": "response.output_item.done", "output_index": 0, "item": item},
                   {"type": "response.completed", "response": {"id": "r", "usage": {"input_tokens": 1, "input_tokens_details": None, "output_tokens": 1, "output_tokens_details": None, "total_tokens": 2}}}]
            out = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in evs); ct = "text/event-stream"
        b = out.encode(); self.send_response(200); self.send_header("content-type", ct); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)
ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
