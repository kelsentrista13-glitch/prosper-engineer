"""PDF Daily Report (A4) dari laporan engineer + foto hari itu. Dirender dengan Chromium Playwright
yang sudah ada di image runner, jadi tidak perlu pustaka PDF tambahan."""
import asyncio
import base64
import os
import re
import threading
import html
import io
from datetime import datetime, timedelta
from pathlib import Path

HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
MAKS_FOTO = 24

CSS = """

body { font-family: Arial, Helvetica, sans-serif; font-size: 7.3pt; color: #000; margin: 0; }
.form { border: 1.5px solid #000; }
table { width: 100%; border-collapse: collapse; }
td, th { padding: 1px 3px; vertical-align: top; }
.judul { text-align: center; font-weight: bold; font-size: 13pt; border-bottom: 1.5px solid #000; padding: 4px; }
.kop td { border-bottom: 1px solid #000; }
.logos { text-align: center; border-right: 1px solid #000; height: 78px; vertical-align: middle; }
.logos img { max-height: 34px; max-width: 150px; margin: 4px 12px; vertical-align: middle; }
.logos .nama { display: inline-block; font-weight: bold; font-size: 10pt; margin: 4px 14px; vertical-align: middle; }
.logos .cap { font-size: 6.5pt; font-weight: bold; margin: -2px 0 4px; }
.logos .owner { font-size: 13pt; letter-spacing: 1px; }
.info { text-align: center; font-size: 7.3pt; width: 36%; }
.info b { display: block; }
.grid td, .grid th { border: 1px solid #000; text-align: center; font-weight: normal; }
.grid .kiri { text-align: left; }
.sek { border-top: 1px solid #000; }
.sek > td { padding: 3px 4px; }
.huruf { width: 14px; font-weight: bold; }
.label { width: 92px; font-weight: bold; }
.isi table td { border-bottom: 1px dotted #555; padding: 0.8px 3px; }
.isi .kat td { font-weight: bold; }
.isi .hd td { font-weight: bold; text-align: center; border-bottom: 1px solid #000; }
.c { text-align: center; } .r { text-align: right; }
.ttd { border-top: 1.5px solid #000; table-layout: fixed; }
.ttd td { text-align: center; vertical-align: top; padding-top: 6px; }
.ttd .garis { height: 46px; position: relative; }
.ttd .garis img { position: absolute; left: 50%; bottom: -10px; transform: translateX(-50%); height: 60px; }
.ttd .nm { border-top: 1px solid #000; margin: 0 10px; font-weight: bold; padding-top: 2px; }
.halaman2 { break-before: page; }
.foto { display: grid; grid-template-columns: repeat(2, 1fr); gap: 6px; padding: 6px; }
.foto figure { margin: 0; break-inside: avoid; border: 1px solid #000; }
.foto img { width: 100%; height: 225px; object-fit: cover; display: block; }
.subfoto { font-weight: bold; padding: 4px 6px; border-bottom: 1px solid #000; background: #eee; break-after: avoid; }
.foto figcaption { font-size: 8pt; padding: 2px 4px; border-top: 1px solid #000; }
.kaki { font-size: 7pt; color: #666; text-align: right; margin-top: 3px; }
"""

PEKERJAAN = os.environ.get("ENGINEER_PEKERJAAN", "Electrical Infrastructure for EV Truck Electrification|ADARO MINING OPERATION (ADMO) SITE")
KONTRAKTOR = os.environ.get("ENGINEER_KONTRAKTOR", "PT PROFIDA SIGNA PERSADA (PROSPER)")
# Logo: file logo-<nama>.png di folder ini; bila tidak ada, ditulis namanya
LOGO_ATAS = os.environ.get("ENGINEER_LOGO_ATAS", "msw:PT MAKMUR SEJAHTERA WISESA")
LOGO_BAWAH = os.environ.get("ENGINEER_LOGO_BAWAH", "kso:KSO PT SIP - PT AMA,prosper:PROSPER")
# Tanda tangan: "Approved by|PT SIP|Nama:Jabatan,Nama:Jabatan;Prepared by|PROSPER|Nama:Jabatan,..."
TTD = os.environ.get("ENGINEER_TTD") or ("Approved by|KSO PT SIP - PT AMA|:Site Engineer,:Construction Manager;"
                                         "Prepared by|PROSPER|Anang Prabowo:Site Manager,Kelsen Trista:PM")
SLOT = ["00-03", "03-06", "06-09", "09-12", "12-15", "15-18", "18-21", "21-24"]
DIR_APP = Path(__file__).parent


def _e(x) -> str:
    return html.escape(str(x or ""))


def _logo(kode_nama: str, kelas="") -> str:
    kode, _, nama = kode_nama.partition(":")
    for ext in (".png", ".jpg"):
        f = DIR_APP / f"logo-{kode.strip()}{ext}"
        if f.exists():
            mime = "image/png" if ext == ".png" else "image/jpeg"
            return f"<img src='data:{mime};base64,{base64.b64encode(f.read_bytes()).decode()}'>"
    return f"<span class='nama {kelas}'>{_e(nama or kode)}</span>"


def _ttd_gambar(nama: str) -> str:
    """Tanda tangan tersimpan: file ttd-<nama-dengan-strip>.png di folder ini (mis. ttd-kelsen-trista.png)."""
    if not nama.strip():
        return ""
    f = DIR_APP / ("ttd-" + re.sub(r"[^a-z0-9]+", "-", nama.lower()).strip("-") + ".png")
    if not f.exists():
        return ""
    return f"<img src='data:image/png;base64,{base64.b64encode(f.read_bytes()).decode()}'>"


def _thumb(path: Path) -> str:
    try:
        from PIL import Image, ImageOps
        Image.MAX_IMAGE_PIXELS = 400_000_000
        try:
            from pillow_heif import register_heif_opener
            register_heif_opener()
        except Exception:
            pass
        img = Image.open(path)
        img.draft("RGB", (900, 900))
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((900, 900))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=75)
        return base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""


def _baris_kerja(rows, kolom_status=True) -> str:
    """Tabel bernomor per kategori: 1. CIVIL WORK / 1.1 ...  (seperti form Pungut)."""
    out, urut = [], {}
    for r in rows:
        k = (r.kategori or "MISCELLANEOUS").upper()
        if k not in urut:
            urut[k] = [len(urut) + 1, 0]
            out.append(f"<tr class='kat'><td colspan='4'>{urut[k][0]}. {_e(k)}</td></tr>")
        urut[k][1] += 1
        no = f"{urut[k][0]}.{urut[k][1]}"
        if kolom_status:
            out.append(f"<tr><td>{no} {_e(r.deskripsi)}</td><td class='c'>{_e(r.lokasi)}</td>"
                       f"<td class='c'>{_e(r.status)}</td><td>{_e(r.keterangan)}</td></tr>")
        else:
            out.append(f"<tr><td colspan='4'>{no} {_e(r.deskripsi)}{(' (' + _e(r.lokasi) + ')') if r.lokasi else ''}</td></tr>")
    return "".join(out) or "<tr><td colspan='4'>-</td></tr>"


def _sek(huruf, label, isi, sub="") -> str:
    return (f"<tr class='sek'><td class='huruf'>{huruf}</td><td class='label'>{label}"
            f"{'<br><span style=font-weight:normal>' + sub + '</span>' if sub else ''}</td>"
            f"<td class='isi'>{isi}</td></tr>")


def html_laporan(lap, items: list, tgl: datetime, foto: list, dir_engineer: Path, tandatangan: bool = False) -> str:
    besok = tgl + timedelta(days=1)
    d = lap.pdf
    hari_en = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][tgl.weekday()]
    kerja, lokasi = (PEKERJAAN.split("|") + [""])[:2]
    b = [f"<html><head><meta charset='utf-8'><style>{CSS}</style></head><body><div class='form'>",
         "<div class='judul'>DAILY REPORT</div>",
         "<table class='kop'><tr><td class='logos'>"
         + "".join(_logo(x, "owner") + f"<div class='cap'>{_e(x.partition(':')[2])}</div>" for x in LOGO_ATAS.split(",") if x)
         + "".join(_logo(x) for x in LOGO_BAWAH.split(",") if x) + "</td>"
         f"<td class='info'>Day/Date<b>{hari_en}/ {tgl.day} {tgl:%B %Y}</b><br>Work :<b>{_e(kerja)}</b><b>{_e(lokasi)}</b>"
         f"<br>Contractor :<b>{_e(KONTRAKTOR)}</b></td></tr></table>"]
    # cuaca + jam kerja
    cu = (list(d.cuaca) + [""] * 8)[:8] if d else [""] * 8
    b.append("<table class='grid'><tr><th rowspan='2' style='width:70px'><b>WEATHER</b></th>"
             "<th colspan='2'>Morning</th><th colspan='2'>Noon</th><th colspan='2'>Afternoon</th><th colspan='2'>Evening</th>"
             "<th><b>TIME</b></th><th>Start</th><th>Finish</th></tr><tr>"
             + "".join(f"<th>{x}</th>" for x in SLOT)
             + f"<td rowspan='2'>Working Hour</td><td rowspan='2'>{_e(d.jam_mulai if d else '')}</td>"
               f"<td rowspan='2'>{_e(d.jam_selesai if d else '')}</td></tr>")
    for i, kond in enumerate(["Sunny", "Light Rain", "Rain"]):
        b.append(f"<tr><td class='kiri'>{kond}</td>" + "".join(
            f"<td>{'&#10003;' if c.lower() == kond.lower() else ''}</td>" for c in cu))
        if i == 1:
            b.append(f"<td>Overtime</td><td colspan='2'>{_e(d.lembur if d else '')}</td>")
        b.append("</tr>")
    b.append("</table><table>")
    # A manpower
    mp = ""
    for kel in ("Site Office", "Site"):
        org = [o for o in (d.manpower if d else []) if o.kelompok.lower() == kel.lower()]
        if org:
            mp += f"<tr class='kat'><td colspan='3'><u>{kel}</u></td></tr>" + "".join(
                f"<tr><td style='width:55%'>{i}. {_e(o.jabatan)}</td><td class='c' style='width:12%'>{o.jumlah}</td><td></td></tr>"
                for i, o in enumerate(org, 1))
    if d and d.manpower:
        mp += f"<tr class='kat'><td>Total</td><td class='c'>{sum(o.jumlah for o in d.manpower)}</td><td></td></tr>"
    b.append(_sek("A", "MANPOWER", f"<table>{mp or '<tr><td>-</td></tr>'}</table>"))
    # B tools
    alat = list(d.alat) if d else []
    sel = []
    for i in range(0, len(alat), 2):
        kiri, kanan = alat[i], (alat[i + 1] if i + 1 < len(alat) else None)
        sel.append(f"<tr><td>{i + 1}. {_e(kiri.nama)}</td><td>{_e(kiri.jumlah)}</td>"
                   + (f"<td>{i + 2}. {_e(kanan.nama)}</td><td>{_e(kanan.jumlah)}</td>" if kanan else "<td></td><td></td>") + "</tr>")
    b.append(_sek("B", "TOOLS/ MATERIALS", "<table><tr class='kat'><td colspan='4'><u>Tools</u></td></tr>"
                  + ("".join(sel) or "<tr><td colspan='4'>-</td></tr>") + "</table>"))
    hd = "<tr class='hd'><td>Description</td><td style='width:70px'>Tower/Area</td><td style='width:72px'>Status</td><td style='width:150px'>Remarks</td></tr>"
    b.append(_sek("C", "WORKS", f"<table>{hd}{_baris_kerja(d.pekerjaan if d else [])}</table>"))
    b.append(_sek("D", "PROBLEMS", f"<table>{_baris_kerja(d.masalah if d else [], kolom_status=False)}</table>"))
    b.append(_sek("E", "UPCOMING PLAN", f"<table>{hd}{_baris_kerja(d.rencana if d else [])}</table>", f"{besok:%d-%b-%y}"))
    b.append("</table>")
    # tanda tangan
    kolom = []
    for blok in TTD.split(";"):
        judul, pt, org = (blok.split("|") + ["", "", ""])[:3]
        kolom.append((judul, pt, [tuple((o.split(":") + [""])[:2]) for o in org.split(",") if o.strip()]))
    b.append("<table class='ttd'><tr>")
    for judul, pt, org in kolom:
        b.append(f"<td colspan='{len(org)}'>{_e(judul)},<br><b>{_e(pt)}</b></td>")
    b.append("</tr><tr>")
    for _, _, org in kolom:
        for nama, jab in org:
            b.append(f"<td><div class='garis'>{_ttd_gambar(nama) if tandatangan else ''}</div><div class='nm'>{_e(nama) or '&nbsp;'}</div>{_e(jab)}</td>")
    b.append("</tr></table></div>")
    # foto
    foto = [r for r in foto if (dir_engineer / r["foto"]).exists()][-MAKS_FOTO:]
    b.append(f"<div class='halaman2 form'><div class='judul'>PHOTO DOCUMENTATION · {tgl:%d %B %Y}</div>")
    ket = [f for f in (getattr(lap, "foto", None) or []) if f.tampil and f.file and (dir_engineer / f.file).exists()]
    if ket:                                  # dikelompokkan per tim / aktivitas, sesuai laporan SPV
        urut = [t.nama for t in getattr(lap, "tim", [])]
        for tim in sorted(dict.fromkeys(f.tim for f in ket), key=lambda x: urut.index(x) if x in urut else 99):
            judul = "Other Activities" if tim.lower() == "lainnya" else tim
            b.append(f"<div class='subfoto'>{_e(judul)}</div><div class='foto'>")
            for f in [f for f in ket if f.tim == tim][:MAKS_FOTO]:
                data = _thumb(dir_engineer / f.file)
                if data:
                    b.append(f"<figure><img src='data:image/jpeg;base64,{data}'><figcaption>{_e(f.caption_en[:110])}</figcaption></figure>")
            b.append("</div>")
    elif foto:
        b.append("<div class='foto'>")
        for r in foto:
            data = _thumb(dir_engineer / r["foto"])
            if data:
                b.append(f"<figure><img src='data:image/jpeg;base64,{data}'><figcaption>{r['waktu'][11:16]} – "
                         f"{_e(r.get('teks', '')[:110]) or 'Site activity'}</figcaption></figure>")
        b.append("</div>")
    else:
        b.append("<p style='padding:8px'><i>No photos submitted today.</i></p>")
    draft = "" if tandatangan else "<b style='color:#b3261e'>DRAFT – waiting for PM approval</b> · "
    b.append(f"</div><div class='kaki'>{draft}{_e(KONTRAKTOR)} · generated {datetime.now():%d/%m/%Y %H:%M}</div></body></html>")
    return "".join(b)


def _render(isi: str, keluar: Path):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        br = p.chromium.launch(executable_path=os.environ.get("PW_CHROMIUM") or None)
        pg = br.new_page()
        pg.set_viewport_size({"width": 733, "height": 1000})      # lebar isi A4 (210-16 mm) pada 96 dpi
        pg.set_content(isi, wait_until="load")
        tinggi = pg.evaluate("document.querySelector('.form').getBoundingClientRect().height") or 1
        skala = max(0.55, min(1.0, 1040 / tinggi))              # form utama muat 1 halaman, seperti form Excel
        pg.pdf(path=str(keluar), format="A4", print_background=True, scale=skala,
               margin={"top": "8mm", "bottom": "8mm", "left": "8mm", "right": "8mm"})
        br.close()


def buat(lap, items: list, tgl: datetime, foto: list, dir_engineer: Path, keluar: Path, tandatangan: bool = False) -> Path:
    isi = html_laporan(lap, items, tgl, foto, dir_engineer, tandatangan)
    keluar.parent.mkdir(parents=True, exist_ok=True)
    keluar.with_suffix(".html").write_text(isi)
    try:   # Playwright sync tidak boleh jalan di dalam event loop: pindahkan ke thread sendiri
        asyncio.get_running_loop()
        galat = []
        t = threading.Thread(target=lambda: _coba(galat, isi, keluar))
        t.start()
        t.join(180)
        if galat:
            raise galat[0]
    except RuntimeError as e:
        if "no running event loop" not in str(e):
            raise
        _render(isi, keluar)
    return keluar


def _coba(galat, isi, keluar):
    try:
        _render(isi, keluar)
    except Exception as e:
        galat.append(e)
