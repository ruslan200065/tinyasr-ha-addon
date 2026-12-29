#!/usr/bin/env python3
"""TinyASR STT add-on server — offline speech-to-text with an OpenAI-compatible API.

Reads Home Assistant add-on options from /data/options.json:
  languages: list of language codes to pre-download (e.g. ["ru", "en", "uk"])
  beam: beam size (1-8, default 4)
  threads: worker threads, 0 = auto (default 0)
  paragraph: insert paragraph/line breaks with tinypar (default true)
  api_key: optional Bearer token required on requests (default "" = no auth)

Models are downloaded on demand from huggingface.co/TelegramMessenger/TinyASR and cached
in /data/models. Endpoints:
  GET  /health, GET /v1/models
  POST /v1/audio/transcriptions   (multipart/form-data or chunked stream, field `file`)
"""
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DATA = Path(os.environ.get("TINYASR_DATA", "/data"))
MODELS = DATA / "models"
OPTS_FILE = DATA / "options.json"
CLI = Path(os.environ.get("TINYASR_CLI", "/opt/tinyasr/tinyasr-cli"))
VAD = MODELS / "silero_vad.onnx"
PARA = MODELS / "tinypar.tpar"
HF_BASE = "https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models/"
PORT = int(os.environ.get("TINYASR_STT_PORT", "18765"))
MAX_BODY = 400 * 1024 * 1024

# language code -> model pack file (from tinyasr models/ directory)
LANG_PACK = {
    "am": "am",
    "ar": "ar",
    "be": "be",
    "bg": "bg-sr-hr-bs-sl-mk", "sr": "bg-sr-hr-bs-sl-mk", "sr_latn": "bg-sr-hr-bs-sl-mk",
    "hr": "bg-sr-hr-bs-sl-mk", "bs": "bg-sr-hr-bs-sl-mk", "sl": "bg-sr-hr-bs-sl-mk",
    "mk": "bg-sr-hr-bs-sl-mk",
    "bn": "bn",
    "el": "el",
    "en": "en-ru-uk", "ru": "en-ru-uk", "uk": "en-ru-uk",
    "es": "en-es-it-pt", "it": "en-es-it-pt", "pt": "en-es-it-pt",
    "fa": "fa",
    "km": "en-km",
    "fr": "fr-de", "de": "fr-de",
    "gu": "gu-bn-pa-si-or-as", "pa": "gu-bn-pa-si-or-as", "si": "gu-bn-pa-si-or-as",
    "or": "gu-bn-pa-si-or-as", "as": "gu-bn-pa-si-or-as",
    "he": "he",
    "hi": "hi-mr-ur", "mr": "hi-mr-ur", "ur": "hi-mr-ur",
    "hu": "hu-fi-et", "fi": "hu-fi-et", "et": "hu-fi-et",
    "id": "id-ms", "ms": "id-ms",
    "ja": "ja",
    "ka": "ka-hy", "hy": "ka-hy",
    "kk": "kk-ky", "ky": "kk-ky",
    "ko": "ko",
    "ku": "ku",
    "lt": "lt-lv", "lv": "lt-lv",
    "mn": "mn",
    "my": "my",
    "nl": "nl-sv-no-da-is-af", "sv": "nl-sv-no-da-is-af", "no": "nl-sv-no-da-is-af",
    "da": "nl-sv-no-da-is-af", "is": "nl-sv-no-da-is-af", "af": "nl-sv-no-da-is-af",
    "pl": "pl-cs-sk", "cs": "pl-cs-sk", "sk": "pl-cs-sk",
    "ro": "ro-sq", "sq": "ro-sq",
    "ta": "ta-te-kn-ml", "te": "ta-te-kn-ml", "kn": "ta-te-kn-ml", "ml": "ta-te-kn-ml",
    "tg": "tg",
    "th": "th-lo", "lo": "th-lo",
    "tk": "tk",
    "tr": "tr-az", "az": "tr-az",
    "tt": "tt-ba", "ba": "tt-ba",
    "uz": "uz",
    "vi": "vi",
    "yue": "yue",
    "zh": "zh",
}

# exact per-language codes inside each pack (must be passed to the recognizer, not the pack name)
PACK_LANGS = {
    "am": ["am"], "ar": ["ar"], "be": ["be"],
    "bg-sr-hr-bs-sl-mk": ["bg", "sr", "sr_latn", "hr", "bs", "sl", "mk"],
    "bn": ["bn"], "el": ["el"],
    "en-es-it-pt": ["en", "es", "it", "pt"],
    "fa": ["fa"], "en-km": ["en", "km"],
    "en-ru-uk": ["en", "ru", "uk"],
    "fr-de": ["fr", "de"],
    "gu-bn-pa-si-or-as": ["gu", "bn", "pa", "si", "or", "as"],
    "he": ["he"], "hi-mr-ur": ["hi", "hi-Deva", "mr", "mr-Deva", "ur"],
    "hu-fi-et": ["hu", "fi", "et"], "id-ms": ["id", "ms"],
    "ja": ["ja", "ja-Hira", "ja-Kana"], "ka-hy": ["ka", "hy"],
    "kk-ky": ["kk", "ky"], "ko": ["ko"],
    "ku": ["ku-Kurmanji", "ku-Sorani"], "lt-lv": ["lt", "lv"],
    "mn": ["mn"], "my": ["my"],
    "nl-sv-no-da-is-af": ["nl", "sv", "no-Bokmål", "no-Nynorsk", "da", "is", "af"],
    "pl-cs-sk": ["pl", "cs", "sk"], "ro-sq": ["ro", "sq"],
    "ta-te-kn-ml": ["ta", "te", "kn", "ml"], "tg": ["tg"],
    "th-lo": ["th", "lo"], "tk": ["tk"], "tr-az": ["tr", "az"],
    "tt-ba": ["tt", "ba"],
    "uz": ["en", "uz-Latn", "uz-Latin-Russian", "uz-Cyrl"],
    "vi": ["vi"], "yue": ["yue"], "zh": ["zh-Hans", "zh-Hant"],
}

OPTS = {
    "languages": ["ru"],
    "beam": 4,
    "threads": 0,
    "paragraph": True,
    "api_key": "",
}
try:
    OPTS.update(json.loads(OPTS_FILE.read_text()))
except Exception:
    pass
API_KEY = str(OPTS.get("api_key") or "").strip()
BEAM = int(OPTS.get("beam") or 4)
THREADS = int(OPTS.get("threads") or 0) or (os.cpu_count() or 2)
PARAGRAPH = bool(OPTS.get("paragraph", True))

_dl_lock = threading.Lock()


def log(*a):
    print(*a, flush=True)


def _download(name: str, fn) -> None:
    url = HF_BASE + name
    tmp = MODELS / (name + ".part")
    log(f"Downloading {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "tinyasr-ha-addon"})
    with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    fn(tmp)


def _gunzip(tmp: Path, out: Path) -> None:
    with gzip.open(tmp, "rb") as src, open(out, "wb") as dst:
        shutil.copyfileobj(src, dst)
    tmp.unlink(missing_ok=True)


def ensure_file(filename: str) -> Path:
    """Ensure a plain file (e.g. silero_vad.onnx) exists in /data/models."""
    out = MODELS / filename
    if out.exists() and out.stat().st_size > 0:
        return out
    with _dl_lock:
        if out.exists() and out.stat().st_size > 0:
            return out
        _download(filename + ".gz", lambda t: _gunzip(t, out))
    return out


def ensure_pack(pack: str) -> Path:
    """Ensure <pack>.tzf exists in /data/models."""
    out = MODELS / f"{pack}.tzf"
    if out.exists() and out.stat().st_size > 0:
        return out
    with _dl_lock:
        if out.exists() and out.stat().st_size > 0:
            return out
        _download(f"{pack}.tzf.gz", lambda t: _gunzip(t, out))
    return out


def resolve_language(requested: str):
    """Return (pack, exact_lang_code) for a requested language code or None."""
    req = (requested or "ru").strip()
    candidates = [req, req.replace("_", "-"), req.split("-")[0], req.split("_")[0]]
    for c in candidates:
        if not c:
            continue
        # exact match inside packs
        for pack, langs in PACK_LANGS.items():
            for lg in langs:
                if lg.lower() == c.lower():
                    # if several packs contain it, prefer the mapped default
                    default = LANG_PACK.get(c.lower()) or LANG_PACK.get(lg.lower())
                    chosen = default if default and c.lower() in [x.lower() for x in PACK_LANGS.get(default, [])] else pack
                    # return the exact code from the chosen pack
                    for exact in PACK_LANGS[chosen]:
                        if exact.lower() == c.lower():
                            return chosen, exact
                    return chosen, lg
        # map base code to its pack
        pack = LANG_PACK.get(c.lower())
        if pack:
            langs = PACK_LANGS.get(pack, [pack])
            exact = next((x for x in langs if x.lower() == c.lower()), langs[0])
            return pack, exact
    return None


def transcribe(audio: Path, lang_code: str, pack: str) -> str:
    tzf = ensure_pack(pack)
    vad = ensure_file("silero_vad.onnx")
    para = ensure_file("tinypar.tpar") if PARAGRAPH else None
    if para is not None and not para.exists():
        para = None
    with tempfile.TemporaryDirectory(prefix="tinyasr-srv-") as td:
        raw = Path(td) / "audio.f32"
        conv = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", str(audio),
             "-ac", "1", "-ar", "16000", "-f", "f32le", str(raw)],
            capture_output=True, text=True)
        if conv.returncode != 0 or not raw.exists() or raw.stat().st_size == 0:
            raise RuntimeError(f"ffmpeg failed: {conv.stderr.strip()[:200]}")
        cmd = [str(CLI), str(tzf), str(vad), str(raw), lang_code, str(THREADS), str(BEAM)]
        if para is not None:
            cmd.append(str(para))
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if proc.returncode != 0:
            raise RuntimeError(f"tinyasr failed: {proc.stderr.strip()[:300]}")
        if proc.stderr.strip():
            log(proc.stderr.strip())
    chunks = json.loads(proc.stdout or "{}").get("chunks", [])
    parts = []
    for c in chunks:
        t = (c.get("text") or "").strip()
        if not t:
            continue
        parts.append("\n" if t in ("\n", "\n\n") else t)
    return " ".join(parts).replace(" \n ", "\n").replace("\n ", "\n").replace(" \n", "\n").strip()


def parse_multipart(content_type: str, body: bytes) -> dict:
    m = re.search(r'boundary="?([^";]+)"?', content_type or "")
    if not m:
        return {}
    boundary = m.group(1).encode()
    fields = {}
    for part in body.split(b"--" + boundary):
        if not part or part in (b"--\r\n", b"--", b"\r\n"):
            continue
        if part.startswith(b"\r\n"):
            part = part[2:]
        if part.endswith(b"\r\n"):
            part = part[:-2]
        head, sep, data = part.partition(b"\r\n\r\n")
        if not sep:
            continue
        nm = re.search(rb'name="([^"]+)"', head)
        if nm:
            fields[nm.group(1).decode()] = data
    return fields


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        log("%s - %s" % (self.address_string(), fmt % args))

    def _json(self, code: int, payload: dict):
        data = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _auth(self) -> bool:
        if not API_KEY:
            return True
        if self.headers.get("Authorization", "") != "Bearer " + API_KEY:
            self._json(401, {"error": {"message": "Invalid API key", "type": "invalid_request_error"}})
            return False
        return True

    def do_GET(self):
        if self.path.startswith("/v1/models"):
            if not self._auth():
                return
            langs = sorted({lg for pack in MODELS.glob("*.tzf") for lg in PACK_LANGS.get(pack.stem, [])})
            models = [{"id": "tinyasr", "object": "model"}] + [
                {"id": "tinyasr-" + lg, "object": "model"} for lg in langs
            ]
            self._json(200, {"object": "list", "data": models})
            return
        if self.path in ("/", "/health"):
            self._json(200, {"status": "ok", "engine": "tinyasr", "languages": sorted(LANG_PACK)})
            return
        self._json(404, {"error": {"message": "not found"}})

    def _read_body(self) -> bytes:
        te = (self.headers.get("Transfer-Encoding") or "").lower()
        if "chunked" in te:
            out = bytearray()
            while True:
                line = self.rfile.readline(65536).strip()
                if not line:
                    break
                try:
                    size = int(line.split(b";")[0], 16)
                except ValueError:
                    break
                if size == 0:
                    while True:
                        l = self.rfile.readline(65536)
                        if l in (b"\r\n", b"\n", b""):
                            break
                    break
                out += self.rfile.read(size)
                self.rfile.read(2)
                if len(out) > MAX_BODY:
                    raise ValueError("body too large")
            return bytes(out)
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ValueError("body too large")
        return self.rfile.read(length) if length else b""

    def do_POST(self):
        if not self.path.startswith("/v1/audio/transcriptions"):
            self._json(404, {"error": {"message": "not found"}})
            return
        if not self._auth():
            return
        try:
            body = self._read_body()
        except Exception as e:
            self._json(400, {"error": {"message": f"bad request body: {e}"}})
            return
        fields = parse_multipart(self.headers.get("Content-Type", ""), body)
        audio_bytes = fields.get("file") or fields.get("audio_file")
        if not audio_bytes:
            self._json(422, {"detail": [{"loc": ["body", "file"], "msg": "field required", "type": "value_error.missing"}]})
            return
        lang_raw = (fields.get("language") or b"ru").decode(errors="ignore")
        resolved = resolve_language(lang_raw)
        if resolved is None:
            self._json(400, {"error": {"message": f"Unsupported language: {lang_raw}"}})
            return
        pack, lang_code = resolved
        fmt = (fields.get("response_format") or b"json").decode(errors="ignore")
        with tempfile.TemporaryDirectory(prefix="tinyasr-up-") as td:
            up = Path(td) / "input.bin"
            up.write_bytes(audio_bytes)
            try:
                text = transcribe(up, lang_code, pack)
            except Exception as e:
                log(f"transcription error: {e}")
                self._json(500, {"error": {"message": str(e)}})
                return
        if fmt == "text":
            data = text.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self._json(200, {"text": text})


def warmup():
    MODELS.mkdir(parents=True, exist_ok=True)
    packs = []
    for lang in OPTS.get("languages") or ["ru"]:
        r = resolve_language(str(lang))
        if r and r[0] not in packs:
            packs.append(r[0])
        elif not r:
            log(f"Warning: unknown language in options: {lang}")
    log(f"Options: languages={OPTS.get('languages')} packs={packs} threads={THREADS} beam={BEAM} paragraph={PARAGRAPH}")
    try:
        ensure_file("silero_vad.onnx")
        if PARAGRAPH:
            ensure_file("tinypar.tpar")
        for p in packs:
            ensure_pack(p)
        log("Models ready: " + ", ".join(sorted(x.stem for x in MODELS.glob("*.tzf"))))
    except Exception as e:
        log(f"Model warmup error (will retry on demand): {e}")


if __name__ == "__main__":
    warmup()
    log(f"tinyasr-stt listening on 0.0.0.0:{PORT}, auth={'on' if API_KEY else 'off'}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
