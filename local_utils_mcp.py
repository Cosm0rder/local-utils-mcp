#!/usr/bin/env python3
"""local-utils-mcp: small utility MCP stdio server for local LLM agents.

Tools (all read-only or local-file-generating; no destructive/external-send ops):
  now()                       current time (local / UTC / unix)
  calculate(expression)       safe arithmetic evaluation (AST-based)
  text_stats(text)            char / word / line counts
  hash_text(text, algo)       hex digest (sha256/sha512/sha1/md5)
  system_status()             read-only host snapshot (load, disk, memory, memgate)
  tts_speak(text, port)       local TTS bridge -> WAV file under the output dir

Stdlib only. Newline-delimited JSON-RPC (MCP stdio).
"""
from __future__ import annotations

import ast
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import urllib.request
import wave
from datetime import datetime, timezone, timedelta

TTS_HOST = os.environ.get("TTS_HOST", "127.0.0.1")
TTS_PORTS = {8765, 8766, 8767, 8768}
OUT_DIR = os.environ.get("MCP_OUT_DIR", os.path.join(os.getcwd(), "output"))


def tool_now(_args):
    n = datetime.now(timezone.utc)
    loc = n.astimezone()
    return ("local: " + loc.strftime("%Y-%m-%d %H:%M:%S %Z") + "\n"
            + "UTC: " + n.strftime("%Y-%m-%d %H:%M:%S") + "\n"
            + "unix: " + str(int(n.timestamp())))


_FUNCS = {k: getattr(math, k) for k in
          ("sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "log", "log2",
           "log10", "exp", "floor", "ceil", "fabs", "pow")}
_FUNCS["abs"] = abs
_FUNCS["round"] = round
_NAMES = {"pi": math.pi, "e": math.e, "tau": math.tau}
_OPS = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b,
        ast.FloorDiv: lambda a, b: a // b, ast.Mod: lambda a, b: a % b,
        ast.Pow: lambda a, b: a ** b}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return node.value
        raise ValueError("only numbers allowed")
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        v = _eval(node.operand)
        return v if isinstance(node.op, ast.UAdd) else -v
    if isinstance(node, ast.Name) and node.id in _NAMES:
        return _NAMES[node.id]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
            and node.func.id in _FUNCS and not node.keywords:
        return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
    raise ValueError("unsupported expression element: " + type(node).__name__)


def tool_calculate(args):
    expr = str(args["expression"])
    result = _eval(ast.parse(expr, mode="eval"))
    if isinstance(result, float):
        result = format(result, ".12g")
    return expr + " = " + str(result)


def tool_text_stats(args):
    t = str(args["text"])
    no_space = len(t.replace(" ", "").replace("\n", "").replace("\t", ""))
    return ("chars: " + str(len(t)) + "\n"
            + "chars_no_space: " + str(no_space) + "\n"
            + "words: " + str(len(t.split())) + "\n"
            + "lines: " + str(len(t.splitlines()) or 1) + "\n"
            + "bytes_utf8: " + str(len(t.encode("utf-8"))))


def tool_hash_text(args):
    algo = str(args.get("algo", "sha256")).lower()
    if algo not in ("sha256", "sha512", "sha1", "md5"):
        raise ValueError("algo must be sha256/sha512/sha1/md5")
    return hashlib.new(algo, str(args["text"]).encode("utf-8")).hexdigest()


def tool_system_status(_args):
    lines = []
    try:
        la = os.getloadavg()
        lines.append("loadavg: %.2f %.2f %.2f" % (la[0], la[1], la[2]))
    except OSError:
        pass
    du = shutil.disk_usage("/")
    lines.append("disk /: free %.1f GB / total %.1f GB" % (du.free / 1e9, du.total / 1e9))
    try:
        out = subprocess.run(["memory_pressure", "-Q"], capture_output=True,
                             text=True, timeout=10).stdout
        for ln in out.splitlines():
            if "percentage" in ln:
                lines.append("memory: " + ln.strip())
    except Exception:
        pass
    mg = os.environ.get("MEMGATE_BIN") or shutil.which("memgate")
    if mg:
        try:
            cmd = [sys.executable, mg, "status"] if mg.endswith(".py") else [mg, "status"]
            out = subprocess.run(cmd,
                                 capture_output=True, text=True, timeout=15)
            txt = (out.stdout or out.stderr).strip()
            lines.append("memgate: " + (txt[:800] if txt else "(no output)"))
        except Exception as e:
            lines.append("memgate: error " + type(e).__name__)
    return "\n".join(lines)


def tool_tts_speak(args):
    text = str(args["text"]).strip()
    if not text:
        raise ValueError("text must be non-empty")
    port = int(args.get("port", 8767))
    if port not in TTS_PORTS:
        raise ValueError("port must be one of 8765-8768")
    body = json.dumps({"text": text}).encode("utf-8")
    req = urllib.request.Request("http://" + TTS_HOST + ":" + str(port) + "/tts",
                                 data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        wav = r.read()
    if wav[:4] != b"RIFF":
        raise RuntimeError("bridge did not return WAV data")
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, datetime.now().strftime("tts-%Y%m%d-%H%M%S.wav"))
    with open(path, "wb") as f:
        f.write(wav)
    dur = ""
    try:
        import io
        with wave.open(io.BytesIO(wav)) as w:
            dur = ", %.1fs, %dHz" % (w.getnframes() / w.getframerate(), w.getframerate())
    except Exception:
        pass
    return "saved: " + path + " (" + str(len(wav)) + " bytes" + dur + ")"


TOOLS = [
    {"name": "now", "description": "Get the current date and time (local and UTC). Use whenever the current time matters.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "calculate", "description": "Evaluate an arithmetic expression safely (supports + - * / // % **, parentheses, and math functions like sqrt, log, sin, floor, plus pi/e). Use for any numeric computation instead of mental math.",
     "inputSchema": {"type": "object", "properties": {"expression": {"type": "string", "description": "e.g. (1234*1.1) + sqrt(2)"}}, "required": ["expression"]}},
    {"name": "text_stats", "description": "Count characters, words, lines and UTF-8 bytes of a text.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "hash_text", "description": "Compute a hex hash digest of a text (sha256 default).",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}, "algo": {"type": "string", "default": "sha256"}}, "required": ["text"]}},
    {"name": "system_status", "description": "Read-only snapshot of this host: load average, free disk, memory pressure, and memgate job status (if memgate is installed).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "tts_speak", "description": "Synthesize speech with a local TTS bridge (POST /tts) and save it as a WAV file. Returns the saved file path. Ports 8765-8768 select the voice variant (default 8767).",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}, "port": {"type": "integer", "default": 8767}}, "required": ["text"]}},
]

_DISPATCH = {"now": tool_now, "calculate": tool_calculate,
             "text_stats": tool_text_stats, "hash_text": tool_hash_text,
             "system_status": tool_system_status, "tts_speak": tool_tts_speak}


def handle(req):
    method = req.get("method", "")
    rid = req.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "local-utils-mcp", "version": "1.0.0"}}}
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": rid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = req.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        fn = _DISPATCH.get(name)
        if fn is None:
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": "unknown tool " + str(name)}}
        try:
            text = fn(args)
            return {"jsonrpc": "2.0", "id": rid, "result": {
                "content": [{"type": "text", "text": text}], "isError": False}}
        except Exception as e:
            return {"jsonrpc": "2.0", "id": rid, "result": {
                "content": [{"type": "text", "text": "error: " + type(e).__name__ + ": " + str(e)}], "isError": True}}
    if rid is not None:
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "method not found: " + method}}
    return None


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
