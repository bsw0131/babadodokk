import hashlib
import json
import logging
import math
import os
import re
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler
from pathlib import Path

CACHE = Path(tempfile.gettempdir()) / "babadodokk-katago-v1181"
LOCK = threading.Lock()
ASSETS = {
    "engine.zip": (
        "https://github.com/lightvector/KataGo/releases/download/v1.18.1/katago-v1.18.1-eigenavx2-linux-x64.zip",
        "33e79780dbe3bf6ee859e16f64952cdfc90f7210c8f71ad978ffcba85ad20d79",
    ),
    "model.txt.gz": (
        "https://media.katagotraining.org/uploaded/networks/models/kata1/kata1-b6c96-s175395328-d26788732.txt.gz",
        "48d6754de3c4754f95bf6a5ca40957a49e5e915aaaeede133a17b9ccf8fa5fcb",
    ),
    "human.bin.gz": (
        "https://github.com/lightvector/KataGo/releases/download/v1.15.0/b18c384nbt-humanv0.bin.gz",
        "637746e44f0efe00ad1245a50aa9bbf0716efe364c43965ead97bd6835d84ab5",
    ),
}


def download(name):
    dest = CACHE / name
    if dest.is_file():
        return dest
    url, checksum = ASSETS[name]
    if url.startswith("https://github.com/"):
        url += f"?cache={int(time.time())}"
    request = urllib.request.Request(url, headers={"User-Agent": "babadodokk-katago/1.0"})
    partial = dest.with_suffix(".part")
    digest = hashlib.sha256()
    try:
        with urllib.request.urlopen(request, timeout=20) as source, partial.open("wb") as target:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
                target.write(chunk)
        if digest.hexdigest() != checksum:
            raise RuntimeError(f"Checksum mismatch: {name}")
        partial.replace(dest)
    except urllib.error.HTTPError as error:
        error.asset = name
        raise
    finally:
        partial.unlink(missing_ok=True)
    return dest


def command(use_human):
    with LOCK:
        CACHE.mkdir(exist_ok=True)
        executable = CACHE / "katago"
        config = CACHE / "analysis_example.cfg"
        if not executable.exists() or not config.exists():
            with zipfile.ZipFile(download("engine.zip")) as archive:
                for name in ("katago", "analysis_example.cfg"):
                    archive.extract(name, CACHE)
            executable.chmod(0o700)
            (CACHE / "engine.zip").unlink()
        model = download("model.txt.gz")
        human = download("human.bin.gz") if use_human else None
    return [
        str(executable), "analysis", "-config", str(config), "-model", str(model),
        *(["-human-model", str(human)] if human else []),
        "-override-config",
        "numAnalysisThreads=1,numSearchThreadsPerAnalysisThread=2,nnMaxBatchSize=4,logToStderr=true",
    ]


def request_query(payload):
    size, moves = payload["size"], payload["moves"]
    mode = payload.get("mode", "move")
    if type(size) is not int or size not in (13, 19) or mode not in ("move", "estimate", "final"):
        raise ValueError
    if not isinstance(moves, list) or len(moves) > 1000:
        raise ValueError
    if mode == "move":
        level = payload["level"]
        if type(level) is not int or not 1 <= level <= 18:
            raise ValueError
        if payload.get("computerColor", "W") != ("W" if len(moves) % 2 else "B"):
            raise ValueError
    for i, move in enumerate(moves):
        if not isinstance(move, list) or len(move) != 2:
            raise ValueError
        color, point = move
        if color != ("W" if i % 2 else "B") or not isinstance(point, str):
            raise ValueError
        if point != "pass" and (
            not re.fullmatch("[A-T][1-9][0-9]?", point)
            or point[0] not in "ABCDEFGHJKLMNOPQRST"[:size]
            or int(point[1:]) > size
        ):
            raise ValueError
    if mode != "move":
        # The final pair of passes stops the game. Let KataGo play out the
        # position immediately before those passes to identify unremoved stones.
        if mode == "final" and len(moves) >= 2 and all(move[1] == "pass" for move in moves[-2:]):
            moves = moves[:-2]
        return dict(
            id="score", rules="chinese", komi=7.5, boardXSize=size, boardYSize=size,
            moves=moves, maxVisits=240 if mode == "final" else 160, includeOwnership=True,
            overrideSettings=dict(reportAnalysisWinratesAs="BLACK", ignorePreRootHistory=False),
        )
    return dict(
        id="human-move", rules="chinese", komi=7.5, boardXSize=size, boardYSize=size,
        moves=moves, maxVisits=32, includePolicy=True,
        overrideSettings=dict(humanSLProfile=f"rank_{level}k", ignorePreRootHistory=False,
                              reportAnalysisWinratesAs="SIDETOMOVE"),
    )


def severely_behind(query, root):
    size = query["boardXSize"]
    min_plies, margin = (64, 18) if size == 13 else (100, 26)
    if sum(point != "pass" for _, point in query["moves"]) < min_plies:
        return False
    winrate = root.get("winrate")
    lead = root.get("scoreLead")
    return (
        isinstance(winrate, (int, float)) and math.isfinite(winrate) and 0 <= winrate <= 0.01
        and isinstance(lead, (int, float)) and math.isfinite(lead) and lead <= -margin
    )


class handler(BaseHTTPRequestHandler):
    def respond(self, status, body):
        message = json.dumps(body, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(message)))
        self.end_headers()
        self.wfile.write(message)

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 32768 or self.headers.get_content_type() != "application/json":
                raise ValueError
            query = request_query(json.loads(self.rfile.read(length)))
        except (KeyError, TypeError, ValueError):
            return self.respond(400, {"error": "Invalid game record"})
        stage = "assets"
        try:
            choosing_move = query["id"] == "human-move"
            engine_command = command(choosing_move)
            stage = "engine"
            run = subprocess.run(
                engine_command, input=json.dumps(query) + "\n",
                text=True, capture_output=True, cwd=CACHE, timeout=30, check=True,
                env={**os.environ, "APPIMAGE_EXTRACT_AND_RUN": "1", "TMPDIR": str(CACHE)},
            )
            field = "humanPolicy" if choosing_move else "ownership"
            result = next(item for item in map(json.loads, run.stdout.splitlines()) if field in item)
            if not choosing_move:
                ownership = result["ownership"]
                lead = result.get("rootInfo", {}).get("scoreLead")
                if (
                    len(ownership) != query["boardXSize"] ** 2
                    or not all(isinstance(value, (float, int)) and math.isfinite(value) for value in ownership)
                    or not isinstance(lead, (float, int)) or not math.isfinite(lead)
                ):
                    raise ValueError("Invalid score estimate")
                return self.respond(200, {"ownership": ownership, "lead": lead})
            policy = result["humanPolicy"]
            if len(policy) != query["boardXSize"] ** 2 + 1:
                raise ValueError("Wrong policy size")
            best = min(result.get("moveInfos", []), key=lambda move: move["order"], default={})
            return self.respond(200, {
                "policy": policy, "pass": best.get("move") == "pass",
                "severelyBehind": severely_behind(query, result.get("rootInfo", {})),
                "profile": query["overrideSettings"]["humanSLProfile"],
            })
        except subprocess.CalledProcessError as error:
            logging.error("KataGo process error: %s", (error.stderr or "")[-3000:])
            detail = f"engine-exit-{error.returncode}"
            if "GLIBC" in (error.stderr or ""):
                detail = "engine-glibc"
            elif "GLIBCXX" in (error.stderr or ""):
                detail = "engine-libstdcxx"
            elif "shared libraries" in (error.stderr or ""):
                missing = re.search(r"\b(lib[a-zA-Z0-9_.+-]+\.so(?:\.[0-9]+)*)", error.stderr)
                detail = "engine-missing-" + (missing.group(1) if missing else "library")
            return self.respond(502, {"error": "KataGo did not return a move", "stage": detail})
        except urllib.error.HTTPError as error:
            return self.respond(502, {"error": "KataGo assets unavailable", "stage": f"download-{error.asset}-http-{error.code}"})
        except (OSError, ValueError, RuntimeError, StopIteration, subprocess.TimeoutExpired) as error:
            logging.exception("KataGo move failed")
            detail = type(error).__name__
            if isinstance(error, urllib.error.URLError):
                detail += "-" + type(error.reason).__name__
            elif isinstance(error, OSError):
                detail += f"-{error.errno}"
            elif str(error).startswith("Checksum mismatch:"):
                detail = str(error)
            return self.respond(502, {"error": "KataGo did not return a move", "stage": stage, "detail": detail})
