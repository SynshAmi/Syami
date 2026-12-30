"""A stand-in for `llama-server` b12774, for the runtime tests: the same command line, `/health`, and
`/v1/chat/completions` with the API key enforced. No model is loaded.

Environment (all optional):
- FAKE_LLM_ARGS: write the command-line arguments here (JSON).
- FAKE_LLM_PORT_TAKEN_ONCE: a marker path. The first start (no marker yet) prints a bind error and
  exits with code 1, as llama-server does when its port is taken.
- FAKE_LLM_CRASH_ONCE: a marker path. The first request whose text is "crash" ends the process.
- FAKE_LLM_SLOW: seconds every request takes, as a prompt does on a processor.
- FAKE_LLM_STARTUP: seconds before /health reports ready.
"""
import argparse
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def main() -> None:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("-m")
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--api-key")
    known, _ = parser.parse_known_args()
    if os.environ.get("FAKE_LLM_ARGS"):
        with open(os.environ["FAKE_LLM_ARGS"], "w", encoding="utf-8") as stream:
            json.dump(sys.argv[1:], stream)
    if known.host != "127.0.0.1":
        print("refusing a non-loopback host", flush=True)
        sys.exit(2)
    marker = os.environ.get("FAKE_LLM_PORT_TAKEN_ONCE")
    if marker and not os.path.exists(marker):
        open(marker, "w").close()
        print("couldn't bind HTTP server socket, hostname: 127.0.0.1, port: %d" % known.port, flush=True)
        sys.exit(1)
    ready_at = time.monotonic() + float(os.environ.get("FAKE_LLM_STARTUP", "0"))
    key = known.api_key

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # quiet
            pass

        def _send(self, status, body):
            data = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/health":
                ok = time.monotonic() >= ready_at
                self._send(200 if ok else 503, {"status": "ok" if ok else "loading model"})
            else:
                self._send(404, {})

        def do_POST(self):
            if self.headers.get("Authorization") != f"Bearer {key}":
                self._send(401, {"error": "invalid api key"})
                return
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
            time.sleep(float(os.environ.get("FAKE_LLM_SLOW", "0")))
            text = body["messages"][-1]["content"] if body.get("messages") else ""
            crash = os.environ.get("FAKE_LLM_CRASH_ONCE")
            if text == "crash" and crash and not os.path.exists(crash):
                open(crash, "w").close()
                os._exit(3)
            content = '{"kind": "search"}' if body.get("response_format") else "ok"
            self._send(200, {"choices": [{"message": {"role": "assistant", "content": content}}],
                             "usage": {"prompt_tokens": 5, "completion_tokens": 3}})

    print(f"listening on {known.host}:{known.port}", flush=True)
    ThreadingHTTPServer((known.host, known.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
