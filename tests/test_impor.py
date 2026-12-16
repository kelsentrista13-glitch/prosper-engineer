"""Uji impor riwayat tanpa WAHA sungguhan:  python3 tests/test_impor.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp())
os.environ.update(GRUP_ENGINEER="999@g.us", ANTHROPIC_API_KEY="x")
import engineer as en  # noqa: E402
import impor_riwayat as ir  # noqa: E402

en.DIR = TMP / "engineer"
ir.RIWAYAT = TMP / "riwayat"
ir.RIWAYAT.mkdir()
(ir.RIWAYAT / "x.txt").write_text(
    "[10/12/26, 08.00.00] PROSPER - ADARO: ‎Messages and calls are end-to-end encrypted.\n"
    "[10/12/26, 08.01.02] Pak Anang: id : orang@gmail.com\npass : Rahasia1\n"
    "‎[10/12/26, 08.02.00] Heri: TP4 bending ‎image omitted\n"
    "[11/12/26, 07.28.51] Nisa Prosper: Induksi batch 1\nbaris kedua\n")

os.environ["TZ"] = "Asia/Jakarta"
import time  # noqa: E402
time.tzset()
from datetime import datetime  # noqa: E402


def TS(*a):
    return datetime(*a).timestamp()


grup = [{"id": {"server": "g.us", "_serialized": "120@g.us"}, "name": "PROSPER - ADARO"},
        {"id": "555@g.us", "name": "Pengeluaran prosper bca"}]
pesan_waha = [{"id": "a", "timestamp": TS(2026, 12, 11, 7, 28, 51), "from": "999@g.us", "body": "Induksi batch 1\nbaris kedua",
               "_data": {"notifyName": "Nisa"}},            # 11/12 07:28 WIB = sama dengan export -> dilewati
              {"id": "b", "timestamp": TS(2026, 12, 16, 9, 0), "from": "999@g.us", "body": "Genset datang", "_data": {"notifyName": "Anang"}},
              {"id": "c", "timestamp": TS(2026, 12, 16, 9, 5), "fromMe": True, "body": "laporan bot"}]


def palsu(path):
    if "/groups" in path:
        return grup
    if "/messages" in path:
        return pesan_waha
    return []


ir._get = palsu

g = ir.cari_grup("adaro")
assert g == {"120@g.us": "PROSPER - ADARO"}, g
p = ir.baca_export((ir.RIWAYAT / "x.txt").read_text(), "PROSPER - ADARO")
assert len(p) == 3, p
assert "Rahasia1" not in json.dumps(p) and "gmail" not in json.dumps(p), p
assert p[1]["media"].startswith("image") and p[1]["teks"] == "TP4 bending", p[1]
assert p[2]["teks"] == "Induksi batch 1\nbaris kedua"
w = ir.ambil_waha("999@g.us", 100)
assert len(w) == 2, w
j = ir.simpan(p + w)
assert sum(j.values()) == 4, j            # 3 export + 1 WAHA baru (duplikat 11/12 dilewati)
assert sum(ir.simpan(p + w).values()) == 0   # aman diulang
semua = en.pesan_sejak(datetime(2026, 12, 9))
assert [r["waktu"] for r in semua] == sorted(r["waktu"] for r in semua)
print("SEMUA OK")
