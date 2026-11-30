"""Local HTTP fixtures for live-mode Gemini adapter fault injection."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread

from google import genai
from google.genai import types
from pydantic import SecretStr

from app.ai_provider import GeminiProvider


@contextmanager
def fault_adapter(settings, fault):
    if not fault:
        yield None
        return
    outcome = fault["outcome"]
    status = {"unavailable": 503, "quota": 429, "malformed": 200}[outcome]
    if status == 200:
        response = ({"candidates": [{"content": {"role": "model", "parts": [{"text": "invalid decision"}]}}]}
                    if fault["operation"] == "decision" else {"embeddings": [{"values": [1.0]}]})
    else:
        response = {"error": {"code": status, "message": "Synthetic evaluation fault",
                              "status": "UNAVAILABLE" if status == 503 else "RESOURCE_EXHAUSTED"}}
    body = json.dumps(response).encode()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server_thread = Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        provider = GeminiProvider(settings.model_copy(update={"gemini_api_key": SecretStr("local-fault")}))
        provider.client.close()
        provider.client = genai.Client(
            api_key="local-fault", vertexai=False,
            http_options=types.HttpOptions(base_url=f"http://127.0.0.1:{server.server_port}",
                                           retry_options=types.HttpRetryOptions(attempts=1)),
        )
        try:
            yield provider
        finally:
            provider.close()
            server.shutdown()
            server_thread.join()
