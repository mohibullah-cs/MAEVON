"""A tiny Groq/OpenAI-compatible server used only by the tests to exercise real HTTP + SSE handling."""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VALID_KEY = "gsk_mockvalidkey1234567890"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, status, obj):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _auth(self):
        if self.headers.get("Authorization") != f"Bearer {VALID_KEY}":
            self._send(401, {"error": {"message": "Invalid API Key"}})
            return False
        return True

    def do_GET(self):
        if not self._auth():
            return
        if self.path.endswith("/models"):
            self._send(200, {"data": [{"id": "mock-llama", "active": True}, {"id": "whisper-large", "active": True}, {"id": "zeta-model", "active": True}]})
        else:
            self._send(404, {"error": {"message": "not found"}})

    def do_POST(self):
        if not self._auth():
            return
        req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        if req["model"] == "retired-model":
            return self._send(404, {"error": {"message": "The model `retired-model` does not exist"}})
        msgs = req["messages"]
        system = msgs[0]["content"]
        user = msgs[-1]["content"]
        if "synonyms" in system:
            return self._send(200, {"choices": [{"message": {"content": "holiday, leave, time off"}}]})
        if req.get("response_format"):  # research
            ev = re.findall(r"\[S(\d+)\] File: [^\n]*\n([^\n]+)", user)
            if not ev:
                content = {"summary": "No evidence.", "key_findings": [], "quotations": [], "limitations": "", "follow_up_questions": []}
            else:
                n, text = ev[0]
                quote = text.split(". ")[0][:90]
                content = {"summary": f"The documents state relevant policy details [S{n}].",
                           "key_findings": [{"finding": "A relevant policy exists", "sources": [int(n)]}],
                           "quotations": [{"quote": quote, "source": int(n)}, {"quote": "This sentence was never in any document at all.", "source": int(n)}],
                           "limitations": "Mock model.", "follow_up_questions": ["What else is covered?"]}
            return self._send(200, {"choices": [{"message": {"content": json.dumps(content)}}]})
        has_ctx = "Context passages" in system
        answer = "Based on your documents [S1], the policy applies. [S99]" if has_ctx else "General answer."
        if req.get("max_tokens") == 5:
            answer = "ok"
        if not req.get("stream"):
            return self._send(200, {"choices": [{"message": {"content": answer}}]})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for word in re.findall(r"\S+\s*", answer):
            self.wfile.write(("data: " + json.dumps({"choices": [{"delta": {"content": word}}]}) + "\n\n").encode())
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")


def start():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/openai/v1"


if __name__ == "__main__":  # manual use for browser testing
    srv, url = start()
    print(url, flush=True)
    threading.Event().wait()
