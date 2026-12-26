"""Simpan PDF daily report ke Google Drive lewat Google Apps Script milik pemilik folder.

Skrip ada di deploy/drive_apps_script.gs (dipasang sekali di script.google.com, Deploy -> Web app).
Bot hanya MENGIRIM file; skrip yang menaruhnya di folder Drive dan mengembalikan link.
Kosongkan DRIVE_URL untuk mematikan. Gagal upload tidak pernah menghentikan laporan.
"""
import base64
import json
import os
import re
import urllib.request
from pathlib import Path

DRIVE_URL = os.environ.get("DRIVE_URL", "").strip()
DRIVE_TOKEN = os.environ.get("DRIVE_TOKEN", "").strip()
CATATAN = Path(__file__).parent / "output" / "engineer" / "drive.json"   # file yang sudah di-upload -> link


def _catatan() -> dict:
    try:
        return json.loads(CATATAN.read_text())
    except Exception:
        return {}


def aktif() -> bool:
    return bool(DRIVE_URL and DRIVE_TOKEN)


def upload(path: Path, bulan: str = "") -> str:
    """Upload satu file. Hasil: link Drive, atau "" bila mati/gagal (dicatat di log)."""
    if not aktif() or not path or not Path(path).exists():
        return ""
    path = Path(path)
    kunci = f"{path.name}|{path.stat().st_size}|{int(path.stat().st_mtime)}"
    lama = _catatan()
    if kunci in lama:                      # laporan yang dikirim ulang: pakai link yang sama, jangan upload dobel
        return lama[kunci]
    m = re.search(r"(\d{4}-\d{2})-\d{2}", path.name)
    isi = {"token": DRIVE_TOKEN, "nama": path.name, "bulan": bulan or (m.group(1) if m else ""),
           "mime": "application/pdf" if path.suffix.lower() == ".pdf" else "application/octet-stream",
           "data": base64.b64encode(path.read_bytes()).decode()}
    try:
        req = urllib.request.Request(DRIVE_URL, data=json.dumps(isi).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:      # Apps Script menjawab lewat redirect (GET)
            hasil = json.loads(r.read().decode() or "{}")
        if hasil.get("ok"):
            print(f"[engineer] Drive: {path.name} -> {hasil.get('url')}", flush=True)
            lama[kunci] = hasil.get("url", "")
            CATATAN.parent.mkdir(parents=True, exist_ok=True)
            CATATAN.write_text(json.dumps(lama, indent=1))
            return lama[kunci]
        print(f"[engineer] Drive ditolak: {hasil.get('error')}", flush=True)
    except Exception as e:
        print(f"[engineer] Drive gagal: {e}", flush=True)
    return ""
