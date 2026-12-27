"""
Impor riwayat percakapan grup ke log bot engineer (sekali jalan, aman diulang: pesan yang sudah ada dilewati).

Sumber:
  1. Export WhatsApp (_chat.txt atau .zip-nya) di folder riwayat/  -> teks saja (export tidak memuat foto)
  2. WAHA: pesan grup yang masih tersimpan di WhatsApp bot (hanya sejak nomor bot masuk grup), foto ikut diunduh

Pemakaian (di dalam container):
  python impor_riwayat.py --cari-grup ADARO     # cetak ID grup yang namanya memuat "ADARO"
  python impor_riwayat.py                       # impor export + WAHA ke output/engineer/log
  python impor_riwayat.py --laporan             # setelah impor, susun laporan susulan (TIDAK dikirim ke grup)

Hal rahasia (password, email/akun, PIN) disamarkan sebelum disimpan.
"""
import argparse
import json
import re
import sys
import urllib.parse
import zipfile
from datetime import datetime
from pathlib import Path

import engineer as eng
import wa

RIWAYAT = eng.ROOT / "riwayat"
BARIS = re.compile(r"^‎?\[(\d{1,2})/(\d{1,2})/(\d{2,4}),? (\d{1,2})[.:](\d{2})(?:[.:](\d{2}))?\] ([^:]+?): ?(.*)$")
SISTEM = ("created the group", "end-to-end encrypted", "added", "joined using", " left", "removed",
          "changed the group", "changed this group", "pinned a message", "deleted this message",
          "This message was deleted", "membuat grup", "terenkripsi end-to-end")


def samarkan(t: str) -> str:
    t = re.sub(r"(?i)\b(pass(word)?|pwd|sandi|kata sandi|pin|otp)\s*[:=]\s*\S+", r"\1 : [DIRAHASIAKAN]", t)
    t = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[email]", t)
    t = re.sub(r"(?<![\d.,])(\+?\d[\d -]{8,}\d)(?![\d.,])", lambda m: "[nomor]" if len(re.sub(r"\D", "", m.group(1))) >= 9 else m.group(1), t)   # rekening / HP / NIK
    return t


# ---------------------------------------------------------------- 1. export WhatsApp
def _teks_export(f: Path) -> str:
    if f.suffix.lower() == ".zip":
        with zipfile.ZipFile(f) as z:
            nama = next((n for n in z.namelist() if n.endswith(".txt")), None)
            return z.read(nama).decode("utf-8", "replace") if nama else ""
    return f.read_text("utf-8", "replace")


def baca_export(teks: str, grup_nama: str = "") -> list:
    out, cur = [], None
    for baris in teks.splitlines():
        m = BARIS.match(baris.replace(" ", " "))
        if not m:
            if cur is not None:
                cur["teks"] += "\n" + baris.replace("‎", "")
            continue
        d, b, th, j, mn, _, nama, isi = m.groups()
        th = int(th) + (2000 if len(th) == 2 else 0)
        nama = nama.replace("⁨", "").replace("⁩", "").strip("~ ‎")
        isi = isi.replace("‎", "").replace("⁨", "").replace("⁩", "").strip()
        cur = None
        if (grup_nama and nama == grup_nama) or any(x in isi for x in SISTEM[-3:]):
            continue        # baris sistem grup / pesan yang dihapus
        rec = {"waktu": f"{th:04d}-{int(b):02d}-{int(d):02d} {int(j):02d}:{mn}", "nama": nama or "?", "teks": isi}
        ml = re.search(r"<attached: ([^>]+)>|(\S+\.\w{2,5}) \(file attached\)", isi)   # export "dengan media" (iPhone / Android)
        md = re.search(r"(image|video|audio|sticker|document|GIF) omitted$", isi)
        if ml:
            rec["lampiran"] = (ml.group(1) or ml.group(2)).strip()
            rec["teks"] = (isi[:ml.start()] + isi[ml.end():]).strip()
            rec["media"] = "image" if re.search(r"\.(jpe?g|png|webp|heic)$", rec["lampiran"], re.I) else "file"
        elif md:
            rec["teks"] = isi[:md.start()].strip()
            rec["media"] = md.group(1) + " (tidak ikut di export)"
        out.append(rec)
        cur = rec
    for r in out:
        r["teks"] = samarkan(r["teks"].strip())
        r["sumber"] = "export"
    return out


FOTO_EXT = re.compile(r"\.(jpe?g|png|webp|heic)$", re.I)


def foto_dari_zip(f: Path, pesan: list) -> int:
    """Export 'dengan media': salin foto di zip ke folder foto bot dan tautkan ke pesannya."""
    n = 0
    if f.suffix.lower() != ".zip":
        return 0
    with zipfile.ZipFile(f) as z:
        isi = {Path(x).name: x for x in z.namelist() if not x.endswith("/")}
        for r in pesan:
            nama = r.pop("lampiran", "")
            if not nama or nama not in isi or not FOTO_EXT.search(nama):
                continue
            tujuan = eng.DIR / "foto" / r["waktu"][:10] / re.sub(r"[^A-Za-z0-9._-]", "", nama)
            tujuan.parent.mkdir(parents=True, exist_ok=True)
            if not tujuan.exists():
                tujuan.write_bytes(z.read(isi[nama]))
            r["foto"] = str(tujuan.relative_to(eng.DIR))
            r["media"] = "image"
            n += 1
    return n


# ---------------------------------------------------------------- 2. WAHA
def _get(path):
    out, _ = wa._req("GET", f"{wa.WAHA_URL}{path}", headers={"X-Api-Key": wa.WAHA_KEY}, timeout=180)
    return json.loads(out or b"null")


def _cari(obj, kata, hasil):
    if isinstance(obj, dict):
        teks = " ".join(str(v) for v in obj.values() if isinstance(v, str))
        ids = [v for v in obj.values() if isinstance(v, str) and v.endswith("@g.us")]
        i = obj.get("id")
        if isinstance(i, dict) and str(i.get("_serialized", "")).endswith("@g.us"):
            ids.append(i["_serialized"])
        if ids and kata.lower() in teks.lower():
            nama = obj.get("name") or obj.get("subject") or (obj.get("groupMetadata") or {}).get("subject") or ""
            hasil.setdefault(ids[0], nama)
        for v in obj.values():
            _cari(v, kata, hasil)
    elif isinstance(obj, list):
        for v in obj:
            _cari(v, kata, hasil)


def cari_grup(kata: str) -> dict:
    hasil = {}
    for path in (f"/api/{wa.SESSION}/groups", f"/api/{wa.SESSION}/chats?limit=500"):
        try:
            _cari(_get(path), kata, hasil)
        except Exception as e:
            print(f"[impor] {path} gagal: {e}", file=sys.stderr)
        if hasil:
            break
    return hasil


def ambil_waha(grup: str, batas: int) -> list:
    q = urllib.parse.urlencode({"limit": batas, "downloadMedia": "true"})
    try:
        data = _get(f"/api/{wa.SESSION}/chats/{urllib.parse.quote(grup)}/messages?{q}") or []
    except Exception as e:
        print(f"[impor] riwayat WAHA tidak bisa dibaca: {e}")
        return []
    out = []
    for p in data if isinstance(data, list) else []:
        if p.get("fromMe") or not p.get("timestamp"):
            continue
        t = datetime.fromtimestamp(p["timestamp"])
        rec = {"waktu": f"{t:%Y-%m-%d %H:%M}", "nama": eng.nama_pengirim(p),
               "teks": samarkan((p.get("body") or "").strip()), "sumber": "waha"}
        if wa.teks_kutipan(p):
            rec["membalas"] = samarkan(wa.teks_kutipan(p))[:200]
        if p.get("hasMedia"):
            m = p.get("media") or {}
            rec["media"] = (m.get("mimetype") or "file").split(";")[0]
            try:
                b = wa._unduh(m)
                if b and b[1].startswith("image/"):
                    f = eng.DIR / "foto" / f"{t:%Y-%m-%d}" / (re.sub(r"[^A-Za-z0-9]", "", wa._id_pesan(p))[-40:] + b[2][-5:])
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_bytes(b[0])
                    rec["foto"] = str(f.relative_to(eng.DIR))
            except Exception:
                rec["media"] += " (foto lama tidak bisa diunduh)"
        out.append(rec)
    return out


# ---------------------------------------------------------------- simpan
def _kunci(r):
    return r["waktu"], re.sub(r"\s+", " ", r.get("teks", ""))[:80]


def simpan(pesan: list) -> dict:
    per_hari = {}
    for r in sorted(pesan, key=lambda r: r["waktu"]):
        per_hari.setdefault(r["waktu"][:10], []).append(r)
    jumlah = {}
    for hari, daftar in per_hari.items():
        f = eng.DIR / "log" / f"{hari}.jsonl"
        f.parent.mkdir(parents=True, exist_ok=True)
        lama = []
        if f.exists():
            for b in f.read_text().splitlines():
                try:
                    lama.append(json.loads(b))
                except ValueError:
                    pass
        ada = {}
        for r in lama:
            ada.setdefault(_kunci(r), []).append(r)
        baru, diubah = [], 0
        for r in daftar:
            sama = ada.get(_kunci(r))
            if sama and not (r.get("foto") and r["foto"] not in {x.get("foto") for x in sama}):
                continue                      # sudah tercatat
            kosong = next((x for x in (sama or []) if not x.get("foto") and x in lama), None)
            if kosong:                        # tercatat dari export tanpa media -> pasang fotonya
                kosong["foto"], kosong["media"] = r["foto"], "image"
                diubah += 1
            elif r.get("teks") or r.get("media"):
                ada.setdefault(_kunci(r), []).append(r)
                baru.append(r)
        if diubah:
            with eng._LOCK:
                tmp = f.with_suffix(".tmp")
                tmp.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lama))
                tmp.replace(f)
            jumlah[hari + " (foto)"] = diubah
        if baru:
            with eng._LOCK, f.open("a") as fh:
                for r in baru:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            jumlah[hari] = len(baru)
    return jumlah


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cari-grup", metavar="NAMA")
    ap.add_argument("--grup-nama", default="PROSPER - ADARO", help="nama grup di export (baris sistem dilewati)")
    ap.add_argument("--batas", type=int, default=2000, help="maks pesan yang diminta dari WAHA")
    ap.add_argument("--tanpa-waha", action="store_true")
    ap.add_argument("--laporan", action="store_true", help="susun laporan susulan setelah impor (tidak dikirim)")
    ap.add_argument("--ulang-laporan", metavar="SEJAK", help="susun ULANG laporan hari ini dari chat sejak 'YYYY-MM-DD HH:MM' "
                                                            "(mis. setelah foto masuk). Tidak dikirim; kirim dengan #daily report hari ini")
    a = ap.parse_args()

    if a.cari_grup:
        g = cari_grup(a.cari_grup)
        for i, n in g.items():
            print(f"{i}\t{n}")
        sys.exit(0 if g else 1)

    pesan = []
    for f in sorted(RIWAYAT.glob("*")) if RIWAYAT.exists() else []:
        if f.suffix.lower() in (".txt", ".zip"):
            p = baca_export(_teks_export(f), a.grup_nama)
            nf = foto_dari_zip(f, p)
            print(f"[impor] export {f.name}: {len(p)} pesan, {nf} foto" + (f" ({p[0]['waktu'][:10]} s/d {p[-1]['waktu'][:10]})" if p else ""))
            pesan += p
    if not a.tanpa_waha:
        for g in sorted(eng.GRUP):
            p = ambil_waha(g, a.batas)
            print(f"[impor] WAHA {g}: {len(p)} pesan" + (f" ({p[0]['waktu'][:10]} s/d {p[-1]['waktu'][:10]})" if p else ""))
            pesan += p
    jumlah = simpan(pesan)
    hari = [k for k in jumlah if "(foto)" not in k]
    print(f"[impor] tersimpan {sum(jumlah[k] for k in hari)} pesan baru di {len(hari)} hari"
          + (f", {min(hari)} s/d {max(hari)}" if hari else "")
          + f"; foto ditautkan ke {sum(v for k, v in jumlah.items() if '(foto)' in k)} pesan lama")

    if a.ulang_laporan:
        teks, pdf = eng.buat_laporan(kirim=False, sejak=datetime.strptime(a.ulang_laporan, "%Y-%m-%d %H:%M"))
        print("\n" + teks.replace(eng.PISAH.strip(), "-------- (pesan berikutnya) --------") + f"\n\n[impor] PDF: {pdf}\nLaporan hari ini sudah diganti. Ketik #daily report hari ini di grup untuk mengirimnya.")
    elif a.laporan:
        # sebelum jam laporan: laporan sementara (laporan malam tetap jalan); sesudahnya: laporan hari ini
        # (bila penjadwal sudah membuatnya, yang tersimpan ditampilkan; tidak ada laporan ganda)
        teks, pdf = eng.keluarkan_laporan("")
        print("\n" + (teks or "(laporan belum ada)").replace(eng.PISAH.strip(), "-------- (pesan berikutnya) --------") + f"\n\n[impor] PDF: {pdf}\n"
              "Laporan ini TIDAK dikirim oleh perintah ini. Ketik #daily report hari ini di grup untuk mengirimnya.")

if __name__ == "__main__":
    main()
