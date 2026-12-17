"""Klien WAHA kecil milik bot engineer (terpisah dari bot voucher)."""
import json
import os
import re
import urllib.request

WAHA_URL = os.environ.get("WAHA_URL", "http://waha:3000").rstrip("/")
WAHA_KEY = os.environ.get("WAHA_API_KEY", "")
SESSION = os.environ.get("WAHA_SESSION", "default")


def _req(method, url, data=None, headers=None, timeout=60):
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get("Content-Type", "")


def waha_post(path, body):
    try:
        out, _ = _req("POST", f"{WAHA_URL}{path}", json.dumps(body).encode(),
                      {"Content-Type": "application/json", "X-Api-Key": WAHA_KEY}, timeout=120)
        return out
    except Exception as e:
        print(f"[engineer] gagal kirim {path}: {e}", flush=True)
        return b""


def kirim_teks(chat, teks, reply_to=None):
    body = {"session": SESSION, "chatId": chat, "text": teks}
    if reply_to:
        body["reply_to"] = reply_to
    waha_post("/api/sendText", body)


def teks_kutipan(p: dict) -> str:
    r = p.get("replyTo") or {}
    q = (p.get("_data") or {}).get("quotedMsg") or {}
    return str(r.get("body") or q.get("body") or "").strip()


def _id_pesan(p: dict) -> str:
    i = p.get("id")
    return i.get("_serialized", "") if isinstance(i, dict) else str(i or "")


def _jenis(isi: bytes, mime: str):
    if isi[:4] == b"%PDF":
        return "application/pdf", ".pdf"
    if isi[:4] == b"\x89PNG":
        return "image/png", ".png"
    if isi[:2] == b"\xff\xd8":
        return "image/jpeg", ".jpg"
    if isi[:4] == b"RIFF" and isi[8:12] == b"WEBP":
        return "image/webp", ".webp"
    if isi[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftyphevc"):
        return "image/heic", ".heic"
    return (mime or "application/octet-stream").split(";")[0], ".bin"


def _unduh(media: dict):
    url = (media or {}).get("url")
    if not url:
        return None
    url = re.sub(r"^https?://[^/]+", WAHA_URL, url)
    isi, ctype = _req("GET", url, headers={"X-Api-Key": WAHA_KEY}, timeout=120)
    mime, ext = _jenis(isi, media.get("mimetype") or ctype)
    return isi, mime, "file" + ext


def ambil_media(p: dict):
    try:
        b = _unduh(p.get("media"))
        if b:
            return b
    except Exception as e:
        print(f"[engineer] unduh media gagal, coba ulang: {e}", flush=True)
    chat, mid = p.get("from", ""), _id_pesan(p)
    try:
        out, _ = _req("GET", f"{WAHA_URL}/api/{SESSION}/chats/{chat}/messages/{mid}?downloadMedia=true",
                      headers={"X-Api-Key": WAHA_KEY}, timeout=120)
        return _unduh(json.loads(out).get("media"))
    except Exception as e:
        print(f"[engineer] unduh ulang gagal: {e}", flush=True)
        return None
