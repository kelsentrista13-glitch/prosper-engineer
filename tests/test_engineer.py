"""Uji bot engineer tanpa WAHA/AI sungguhan:  python3 tests/test_engineer.py
- obrolan biasa di grup engineer: dicatat, tidak dibalas; grup lain diabaikan
- '#status', '#selesai N', '#revisi ...' (AI 'ubah' -> laporan revisi + PDF), '#tanya' (AI 'tanya')
- laporan malam: teks + PDF ke grup."""
import os
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp())
os.environ.update(ENGINEER_TOKEN="tok", GRUP_ENGINEER="999@g.us", ANTHROPIC_API_KEY="x", ENGINEER_PENYETUJU="0812345", ENGINEER_TTD_OTOMATIS="0")

import wa as wb  # noqa: E402
import engineer as en  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

en.DIR = TMP / "engineer"
en.STATE = en.DIR / "open.json"
keluar = []


class T:
    def __init__(self, target, args, daemon):
        self.t, self.a = target, args

    def start(self):
        self.t(*self.a)


en.threading = types.SimpleNamespace(Thread=T, Lock=__import__("threading").Lock)
wb.kirim_teks = lambda chat, t, r=None: keluar.append(("TEKS", chat, t))
wb.waha_post = lambda path, body: keluar.append(("FILE", body["chatId"], body["file"]["filename"])) or ""
from PIL import Image  # noqa: E402
Image.new("RGB", (800, 600), (120, 140, 160)).save(TMP / "f.jpg")
wb.ambil_media = lambda p: ((TMP / "f.jpg").read_bytes(), "image/jpeg", "foto.jpg")

L = en.Laporan(spv="Heri 20:05", cuaca="hujan 15.00-16.30",
               tim=[en.Tim(nama="Team Supri", manpower="12 orang", aktivitas=["Pabrikasi besi LG-2"],
                           aktivitas_tambahan=["Bending pad TP4 (foto)"], rencana=["Lanjut pabrikasi besi LG-2"],
                           rencana_tambahan=["Siapkan decking beton"])],
               catatan=["tim sogol menunggu jadwal induksi"],
               foto=[en.FotoKet(no=1, tim="Team Supri", aktivitas="Bending pad TP4", caption_en="Rebar bending pad TP4")],
               items=[en.Item(judul="Induksi Tim Supri", pic="Nisa", sejak="2026-11-21", status="pending", catatan=""),
                      en.Item(judul="Genset sewa", pic="Anang", sejak="2026-11-29", status="selesai", catatan="datang")],
               risiko=["Jalur tutup 11-18 Des"],
               rencana=[en.Tugas(nama="Heri", peran="SPV lapangan", tugas=["Lanjut bending TP4"]),
                        en.Tugas(nama="Nisa", peran="HSE", tugas=["Kejar ID badge"]),
                        en.Tugas(nama="Anang", peran="Manager", tugas=["Follow up stub ke SIP"])],
               keputusan=[])
dilihat = {}
def _analisa(pesan, state, now):
    dilihat.update(pesan=pesan)
    f = en.daftar_foto(pesan)
    L.foto[0].file = f[0]["foto"] if f else ""
    return L


en.analisa = _analisa
jawab = {}
en.obrolan = lambda teks, nama, kutip="": jawab["j"]

import app as aplikasi  # noqa: E402
c = TestClient(aplikasi.app)


def kirim(**pl):
    c.post("/waha/tok", json={"event": "message", "payload": dict(
        {"from": "999@g.us", "participant": "6281@c.us", "_data": {"notifyName": "Heri"}, "body": ""}, **pl)})


kirim(body="wkwkwk mantap")
kirim(body="Lanjut bending TP4", hasMedia=True, media={"url": "x", "mimetype": "image/jpeg"}, id="false_999@g.us_ABC_6281@c.us")
assert keluar == [], keluar
log = en.pesan_sejak(__import__("datetime").datetime.now() - __import__("datetime").timedelta(hours=1))
assert len(log) == 2 and log[1].get("foto"), log
print("ok: obrolan & foto dicatat diam-diam")

kirim(body="#status")
assert keluar[-1][0] == "TEKS" and "Induksi Tim Supri" in keluar[-1][2], keluar[-1]   # dari engineer_awal.json
kirim(body="#selesai 5 genset datang")
assert "Ditutup: Genset" in keluar[-1][2], keluar[-1]
print("ok: #status, #selesai")

keluar.clear()
os.environ["PW_CHROMIUM"] = os.environ.get("PW_CHROMIUM", "/usr/bin/google-chrome")
en.buat_laporan()
jenis = [k[0] for k in keluar]
assert jenis == ["TEKS", "FILE", "TEKS", "TEKS"] and keluar[0][1] == "999@g.us", keluar
assert "RENCANA KERJA BESOK" in keluar[2][2] and "FOLLOW UP" not in keluar[0][2] + keluar[2][2]
assert "CATATAN ENGINEER" in keluar[3][2] and "FOLLOW UP" in keluar[3][2] and "RENCANA KERJA" not in keluar[3][2]
keluar[0] = ("TEKS", keluar[0][1], keluar[0][2] + keluar[2][2] + keluar[3][2])
assert "Aktifitas Harian" in keluar[0][2] and "_*Team Supri*_" in keluar[0][2] and "◦ Bending pad TP4" in keluar[0][2], keluar[0][2]
assert "📷 1 foto: Bending pad TP4" in keluar[0][2] and "RENCANA KERJA BESOK" in keluar[0][2]
assert "🔵 FOLLOW UP" in keluar[0][2] and "*Nisa*" in keluar[0][2] and "👷 *Manpower:"  in keluar[0][2] and "Genset sewa" in keluar[0][2]
pdf = sorted((en.DIR / "laporan").glob("*.pdf"))[0]
assert pdf.read_bytes()[:4] == b"%PDF" and "base64" in pdf.with_suffix(".html").read_text()
print("ok: laporan malam teks + PDF (dengan foto) ke grup:", pdf.name, pdf.stat().st_size, "byte")

keluar.clear()
jawab["j"] = en.Jawab(jenis="tanya", jawaban="Stub belum ada tanggal.", laporan=None)
kirim(body="#stub kapan datang")
assert keluar == [("TEKS", "999@g.us", "Stub belum ada tanggal.")], keluar
L2 = L.model_copy(update={"progres": ["Tim Supri selesai bending TP4"]})
jawab["j"] = en.Jawab(jenis="ubah", jawaban="Progres TP4 diperbarui.", laporan=L2)
keluar.clear()
kirim(body="#revisi TP4 udah kelar bending", replyTo={"id": "X", "body": "ENGINEER PROSPER - Laporan Malam"})
assert [k[0] for k in keluar] == ["TEKS", "TEKS", "FILE", "TEKS", "TEKS"] and "REVISI" in keluar[1][2] and "selesai bending" in keluar[1][2], keluar
print("ok: #tanya dijawab, #revisi -> laporan revisi + PDF")

# obrolan memperjelas rencana besok: dicatat, laporan TIDAK direvisi / tidak dikirim ulang, lalu masuk analisa berikutnya
keluar.clear()
jawab["j"] = en.Jawab(jenis="rencana", jawaban="Siap, dicatat: Tim A besok fokus LG-2.", catatan_rencana=["Tim A fokus LG-2 dulu"])
kirim(body="#besok tim A fokus LG-2 dulu ya")
assert keluar == [("TEKS", "999@g.us", "Siap, dicatat: Tim A besok fokus LG-2.")], keluar
assert en._baca_state()["catatan_rencana"][0]["teks"] == "Tim A fokus LG-2 dulu"
assert "Tim A fokus LG-2 dulu" in en._teks_rencana(en._baca_state())
print("ok: obrolan rencana besok dicatat tanpa revisi laporan")

# tidak jelas -> bot bertanya dulu; jawaban "masukkan" -> AI menerima teks asli + jawaban -> revisi
keluar.clear()
jawab["j"] = en.Jawab(jenis="konfirmasi", jawaban="Mau saya masukkan ke daily report, atau cuma informasi?")
kirim(body="#tadi genset SIP sudah datang")
assert keluar == [("TEKS", "999@g.us", "Mau saya masukkan ke daily report, atau cuma informasi?")], keluar
assert "genset SIP" in en._baca_state()["konfirmasi"]["999@g.us"]["teks"]
dikirim = {}
asli_obrolan = en.obrolan
en.obrolan = lambda teks, nama, kutip="": dikirim.update(t=teks) or en.Jawab(jenis="ubah", jawaban="Dimasukkan.", laporan=L2)
keluar.clear()
kirim(body="#masukkan")
assert "genset SIP" in dikirim["t"] and "JAWABAN KONFIRMASI" in dikirim["t"] and "masukkan" in dikirim["t"], dikirim
assert keluar[0] == ("TEKS", "999@g.us", "Dimasukkan.") and "konfirmasi" not in en._baca_state() or "999@g.us" not in en._baca_state()["konfirmasi"]
en.obrolan = asli_obrolan
print("ok: tidak jelas -> tanya 'daily report atau info?' dulu; jawaban dipakai bersama pesan asli")

# bahasa bebas -> AI menangkap maksud: minta laporan / status
from datetime import datetime as _dt  # noqa: E402
hari_ini = f"{_dt.now():%Y-%m-%d}"
keluar.clear()
jawab["j"] = en.Jawab(jenis="laporan", tanggal=hari_ini, jawaban="Siap, ini laporan hari ini.")
kirim(body="#daily report hari ini keluarkan")
assert [k[0] for k in keluar] == ["TEKS", "TEKS", "FILE", "TEKS", "TEKS"] and "Aktifitas Harian" in keluar[1][2], keluar
keluar.clear()
jawab["j"] = en.Jawab(jenis="laporan", tanggal="2026-01-01", jawaban="Saya cek.")
kirim(body="#laporan tgl 1 januari")
assert "tidak ada" in keluar[-1][2] and hari_ini in keluar[-1][2], keluar
keluar.clear()
jawab["j"] = en.Jawab(jenis="status", jawaban="")
kirim(body="#apa aja yg masih open")
assert "🔴 OPEN" in keluar[-1][2], keluar
# sebelum jam laporan & belum ada laporan hari ini -> laporan SEMENTARA, batas chat tidak maju, jam 21 tetap jalan
(en.DIR / "laporan" / f"{hari_ini}.txt").unlink()
terakhir = en._baca_state()["terakhir"]
en.JAM = "23:59"
keluar.clear()
jawab["j"] = en.Jawab(jenis="laporan", tanggal="", jawaban="Siap.")
kirim(body="#daily report hr ini")
assert "sementara" in keluar[1][2] and en._baca_state()["terakhir"] == terakhir, keluar
assert not (en.DIR / "laporan" / f"{hari_ini}.txt").exists() and (en.DIR / "laporan" / f"{hari_ini}-sementara.txt").exists()
en.JAM = "21:00"
print("ok: '#daily report hari ini' / '#laporan kemarin' / '#apa yg open' ditangkap AI; laporan sementara sebelum jam 21")

import engineer_pdf  # noqa: E402
ttd = []
asli = engineer_pdf.buat
engineer_pdf.buat = lambda *a, **k: ttd.append(k.get("tandatangan")) or asli(*a, **k)
keluar.clear()
kirim(body="#ok")                                   # Heri (6281) bukan PM
assert "hanya PM" in keluar[-1][2] and ttd == [], keluar
kirim(body="#ok", participant="62812345@c.us", _data={"notifyName": "Kelsen"})
assert ttd == [True] and keluar[-1][0] == "FILE" and "(DRAFT)" not in keluar[-1][2], (ttd, keluar)
assert "disetujui" in keluar[-2][2], keluar
jawab["j"] = en.Jawab(jenis="ubah", jawaban="ok diubah", laporan=L2)
kirim(body="#revisi tambah catatan")
fl = [k for k in keluar if k[0] == "FILE"]
assert ttd[-1] is False and "(DRAFT)" in fl[-1][2], (ttd, fl[-1])
print("ok: mode #ok (ENGINEER_TTD_OTOMATIS=0): tanda tangan hanya setelah #ok PM; revisi kembali DRAFT")
en.TTD_OTOMATIS = True
kirim(body="#revisi lagi")
fl = [k for k in keluar if k[0] == "FILE"]
assert ttd[-1] is True and "(DRAFT)" not in fl[-1][2], (ttd, fl[-1])
print("ok: mode default: tanda tangan PM otomatis")

n = len(keluar)
kirim(body="#id")
kirim(body="#status", **{"from": "111@g.us"})   # grup voucher: bot engineer diam
assert len(keluar) == n, keluar[n:]
print("ok: #id dan grup voucher diabaikan bot engineer")
print("SEMUA OK")
