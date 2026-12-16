"""Tutup item OPEN tanpa AI:  python tutup_item.py "Gambar LG"   (cocok bila judul memuat teks itu, huruf besar/kecil diabaikan)"""
import sys
from datetime import datetime

import engineer as e

kata = " ".join(sys.argv[1:]).strip().lower()
if not kata:
    sys.exit("Pakai: python tutup_item.py <sebagian judul>")
with e._LOCK:
    s = e._baca_state()
    t = [i for i in s.get("items", []) if kata in i.get("judul", "").lower()]
    s["items"] = [i for i in s.get("items", []) if i not in t]
    s.setdefault("ditutup", []).extend(dict(i, oleh="manual", tanggal=f"{datetime.now():%Y-%m-%d %H:%M}") for i in t)
    e._tulis_state(s)
print("Ditutup:", [i["judul"] for i in t] or "(tidak ada yang cocok)")
