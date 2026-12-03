"""Run on a host with KataGo and a model, behind an HTTPS reverse proxy."""
import hmac
import json
import os
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer

TOKEN = os.environ["KATAGO_ANALYSIS_TOKEN"]
COMMAND = [
    os.environ.get("KATAGO_BINARY", "katago"), "analysis",
    "-config", os.environ["KATAGO_CONFIG"], "-model", os.environ["KATAGO_MODEL"],
    "-override-config", "numAnalysisThreads=1,numSearchThreadsPerAnalysisThread=2,nnMaxBatchSize=4",
]


class AnalysisHandler(BaseHTTPRequestHandler):
    def send_json(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_GET(self):
        if self.path == "/healthz":
            return self.send_json(200, {"status": "ok"})
        self.send_json(404, {"error": "Not found"})

    def do_POST(self):
        if self.path != "/analyze":
            return self.send_json(404, {"error": "Not found"})
        authorization = self.headers.get("Authorization", "").encode()
        if not hmac.compare_digest(authorization, ("Bearer " + TOKEN).encode()):
            return self.send_json(401, {"error": "Unauthorized"})
        self.connection.settimeout(5)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 32768:
                raise ValueError("Invalid length")
            query = json.loads(self.rfile.read(length))
            if not isinstance(query, dict) or query.get("maxVisits") != 64:
                raise ValueError("Invalid query")
        except (OSError, ValueError):
            return self.send_json(400, {"error": "Invalid query"})
        try:
            engine = subprocess.run(
                COMMAND, input=json.dumps(query) + "\n", text=True,
                capture_output=True, check=True, timeout=16,
            )
            for line in engine.stdout.splitlines():
                result = json.loads(line)
                if result.get("id") == query["id"] and "moveInfos" in result:
                    return self.send_json(200, result)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            pass
        self.send_json(502, {"error": "KataGo analysis failed"})


if __name__ == "__main__":
    HTTPServer((os.environ.get("KATAGO_BIND", "127.0.0.1"), int(os.environ.get("PORT", "8080"))), AnalysisHandler).serve_forever()
