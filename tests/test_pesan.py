"""Laporan malam = 3 pesan + 1 PDF: aktivitas, PDF, rencana besok, catatan engineer."""
import os
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("ANTHROPIC_API_KEY", "x")
os.environ.setdefault("GRUP_ENGINEER", "1@g.us")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import drive  # noqa: E402
import engineer as eng  # noqa: E402

keluar = []
eng._bridge = lambda: SimpleNamespace(kirim_teks=lambda chat, t, r=None: keluar.append(t))
eng.kirim_pdf = lambda chat, pdf: keluar.append("PDF")
eng.tujuan = lambda: ["1@g.us"]
drive.upload = lambda p, bulan="": "https://drive/x"


def tim(rencana):
    return SimpleNamespace(nama="Tim A", manpower="12", aktivitas=["Galian TP4"], aktivitas_tambahan=[],
                           rencana=rencana, rencana_tambahan=[])


def lap(rencana):
    return SimpleNamespace(spv="x", cuaca="Cerah", tim=[tim(rencana)], catatan=[], progres=[], foto=[], items=[],
                           risiko=["Hujan"], rencana=[SimpleNamespace(nama="Heri", tugas=["Cek galian"])],
                           keputusan=[], pdf=None)


for rencana in (["Cor TP4"], []):
    keluar.clear()
    eng.kirim_laporan(eng.format_laporan(lap(rencana), [], datetime(2026, 12, 27), False), Path("x.pdf"))
    assert len(keluar) == 4 and keluar[1] == "PDF", keluar
    p1, _, p2, p3 = keluar
    assert p1.startswith("*Aktifitas Harian*") and p1.endswith("https://drive/x"), p1
    assert p2.startswith("*📅 RENCANA KERJA BESOK") and "CATATAN ENGINEER" not in p2 and "FOLLOW UP" not in p2, p2
    assert ("Cor TP4" if rencana else "Belum ada rencana") in p2, p2
    assert p3.startswith("*🛠️ CATATAN ENGINEER*") and "FOLLOW UP" in p3 and "RENCANA KERJA" not in p3, p3
# laporan lama (2 pesan) yang diminta ulang lewat "#daily report <tanggal>" keluar dalam format baru
baru = eng.format_laporan(lap(["Cor TP4"]), [], datetime(2026, 12, 25), False)
kiri, _, kanan = baru.rpartition(eng.PISAH)
lama = kiri + "\n━━━━━━━━━━━━\n" + kanan.lstrip("\n") + "\n\n_Balas dengan # untuk revisi / tutup item_"
assert lama.count(eng.PISAH.strip()) == 1
keluar.clear()
eng.kirim_laporan(lama, Path("x.pdf"))
assert len(keluar) == 4 and eng.bagian_laporan(lama) == eng.bagian_laporan(baru), keluar
assert not any("Balas dengan" in t or "#" in t for t in keluar), keluar
print("SEMUA OK (3 pesan + PDF)")
