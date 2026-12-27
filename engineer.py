"""
Bot ENGINEER untuk grup proyek (mis. "PROSPER - ADARO"), terpisah dari grup voucher.

- Semua pesan & foto di grup GRUP_ENGINEER dicatat diam-diam (bot tidak membalas obrolan biasa).
- Bot hanya merespons pesan berawalan "#" (obrolan lain diabaikan, tapi tetap dicatat):
    #status            daftar item OPEN / PENDING
    #selesai 3 [cat]   tutup item nomor 3
    #laporan           buat laporan sekarang
    #ok                (hanya bila ENGINEER_TTD_OTOMATIS=0) PM menyetujui -> PDF bertanda tangan
    #<apa saja>        AI menangkap maksudnya: menjawab pertanyaan, atau merevisi / menambah laporan
                       (mis. "#revisi TP4 sudah selesai bending", "#tambahkan genset sudah datang")
- Setiap hari jam ENGINEER_JAM (default 21:00, zona TZ container = WIB) AI membaca percakapan
  sejak laporan terakhir, memperbarui daftar open, lalu mengirim ke grup: teks laporan + rencana
  kerja besok per orang, dan PDF daily report beserta foto hari itu.
  ENGINEER_LAPOR_KE (opsional) = kirim ke nomor pribadi itu, bukan ke grup.
Tidak menyentuh Prosper dan tidak memakai kode bot voucher sama sekali.
"""
import base64
import json
import os
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel, Field

ROOT = Path(__file__).parent
DIR = ROOT / "output" / "engineer"
STATE = DIR / "open.json"
AWAL = ROOT / "engineer_awal.json"          # daftar open awal (dari export chat), dipakai bila STATE belum ada
PENGETAHUAN = Path(os.environ.get("ENGINEER_PENGETAHUAN", str(ROOT / "pengetahuan-engineer.md")))
GRUP = {g.strip() for g in os.environ.get("GRUP_ENGINEER", "").split(",") if g.strip()}
JAM = os.environ.get("ENGINEER_JAM", "21:00")
MAKS_FOTO = int(os.environ.get("ENGINEER_MAKS_FOTO", "20"))


def _nomor_chat(x: str) -> str:
    x = (x or "").strip()
    if not x or "@" in x:
        return x
    x = re.sub(r"\D", "", x)
    if x.startswith("0"):
        x = "62" + x[1:]
    return x + "@c.us"


LAPOR_KE = _nomor_chat(os.environ.get("ENGINEER_LAPOR_KE", ""))
# Tanda tangan PM di PDF: 1 (default) = otomatis di setiap daily report. 0 = hanya setelah #ok dari ENGINEER_PENYETUJU.
TTD_OTOMATIS = os.environ.get("ENGINEER_TTD_OTOMATIS", "1") != "0"
# Nomor WA yang boleh menyetujui laporan (#ok), dipakai bila ENGINEER_TTD_OTOMATIS=0.
PENYETUJU = {re.sub(r"\D", "", x).replace("08", "628", 1) if re.sub(r"\D", "", x).startswith("08") else re.sub(r"\D", "", x)
             for x in os.environ.get("ENGINEER_PENYETUJU", "").split(",") if x.strip()}
_LOCK = threading.Lock()


# ---------------------------------------------------------------- penyimpanan
def _baca_state() -> dict:
    for f in (STATE, AWAL):
        if f.exists():
            try:
                return json.loads(f.read_text())
            except ValueError:
                pass
    return {"items": [], "terakhir": ""}


def _tulis_state(s: dict):
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=1))
    tmp.replace(STATE)


def _log_file(t: datetime) -> Path:
    return DIR / "log" / f"{t:%Y-%m-%d}.jsonl"


def nama_pengirim(p: dict) -> str:
    d = p.get("_data") or {}
    nama = d.get("notifyName") or d.get("pushName") or p.get("notifyName") or ""
    x = p.get("participant") or d.get("author") or p.get("from", "")
    x = x.get("_serialized", "") if isinstance(x, dict) else str(x)
    return nama or x.split("@")[0]


def catat(p: dict, foto: Path = None):
    t = datetime.fromtimestamp(p.get("timestamp") or time.time())
    wb = _bridge()
    rec = {"waktu": f"{t:%Y-%m-%d %H:%M}", "nama": nama_pengirim(p), "teks": (p.get("body") or "").strip()}
    kutip = wb.teks_kutipan(p)
    if kutip:
        rec["membalas"] = kutip[:200]
    m = p.get("media") or {}
    if p.get("hasMedia"):
        rec["media"] = (m.get("mimetype") or "file").split(";")[0] + (f" {m.get('filename')}" if m.get("filename") else "")
    if foto:
        rec["foto"] = str(foto.relative_to(DIR))
    f = _log_file(t)
    f.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK, f.open("a") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _simpan_foto(p: dict):
    """Unduh foto segera (link WAHA cepat kedaluwarsa), lalu catat pesannya."""
    foto = None
    try:
        wb = _bridge()
        b = wb.ambil_media(p)
        if b and b[1].startswith("image/"):
            t = datetime.fromtimestamp(p.get("timestamp") or time.time())
            foto = DIR / "foto" / f"{t:%Y-%m-%d}" / (re.sub(r"[^A-Za-z0-9]", "", wb._id_pesan(p))[-40:] + b[2][-5:])
            foto.parent.mkdir(parents=True, exist_ok=True)
            foto.write_bytes(b[0])
    except Exception as e:
        print(f"[engineer] foto gagal diunduh: {e}", flush=True)
    catat(p, foto)


def pesan_sejak(sejak: datetime) -> list:
    out, d = [], sejak.date()
    while d <= datetime.now().date():
        f = DIR / "log" / f"{d:%Y-%m-%d}.jsonl"
        if f.exists():
            for baris in f.read_text().splitlines():
                try:
                    r = json.loads(baris)
                except ValueError:
                    continue
                if r.get("waktu", "") > f"{sejak:%Y-%m-%d %H:%M}":
                    out.append(r)
        d += timedelta(days=1)
    return sorted(out, key=lambda r: r.get("waktu", ""))     # riwayat impor bisa ditambahkan tidak berurutan


# ---------------------------------------------------------------- AI
class Item(BaseModel):
    judul: str = Field(description="Hal yang masih open/pending, singkat dan spesifik (apa, lokasi, angka penting)")
    pic: str = Field(description="Orang yang harus follow up, sesuai peran di PENGETAHUAN (mis. Heri, Nisa, Anang)")
    sejak: str = Field(description="Tanggal item pertama muncul, format YYYY-MM-DD. Pertahankan tanggal lama untuk item lama")
    status: str = Field(description="'open', 'pending' (menunggu pihak lain), atau 'selesai' (bila hari ini terbukti selesai)")
    catatan: str = Field(description="Catatan internal singkat (maks 6 kata), tidak ditampilkan di laporan. Boleh kosong")


class Tugas(BaseModel):
    nama: str = Field(description="Nama orang, mis. Heri")
    peran: str = Field(description="Peran singkat, mis. SPV lapangan")
    tugas: List[str] = Field(description="Tugas/follow up besok di bidangnya, urut prioritas, kalimat perintah singkat")


class Tim(BaseModel):
    nama: str = Field(description="Kode tim: 'Tim A' (= tim Supri) atau 'Tim B' (= tim Suryono/Sogol). Jangan pakai nama mandor")
    manpower: str = Field(description="Jumlah orang, mis. '12 orang'. Kosong bila tidak diketahui")
    aktivitas: List[str] = Field(description="Aktivitas hari ini PERSIS dari laporan 'Aktifitas Harian' SPV (urutan & isi sama, "
                                             "hanya rapikan ejaan). Bila SPV belum kirim: isi dari chat/foto hari itu")
    aktivitas_tambahan: List[str] = Field(default_factory=list, description="Aktivitas tim ini yang terlihat di chat/foto hari ini "
                                                                            "tapi TIDAK ada di laporan SPV. Kosong bila tidak ada")
    rencana: List[str] = Field(description="Rencana kerja besok tim ini PERSIS dari laporan SPV")
    rencana_tambahan: List[str] = Field(default_factory=list, description="Usulan tambahan untuk besok dari chat / item open "
                                                                          "(mis. follow up, persiapan material) yang belum ada di rencana SPV")


class FotoKet(BaseModel):
    no: int = Field(description="Nomor foto seperti label 'Foto #n' di input")
    tim: str = Field(description="Kode tim persis seperti di 'tim' ('Tim A' / 'Tim B'), atau 'Lainnya'")
    aktivitas: str = Field(description="Aktivitas yang terlihat, bahasa Indonesia singkat, mis. 'Pabrikasi besi LG-2'")
    caption_en: str = Field(description="Caption formal English for the owner PDF, e.g. 'Rebar fabrication LG-2'")
    tampil: bool = Field(default=True, description="false bila foto bukan pekerjaan atau memuat hal sensitif "
                                                  "(KTP, dokumen pribadi, hasil MCU, harga, candaan)")
    file: str = Field(default="", description="Biarkan kosong (diisi sistem)")


class Laporan(BaseModel):
    spv: str = Field(default="", description="Nama pengirim & jam laporan 'Aktifitas Harian' SPV hari ini, mis. 'Heri 20:05'. "
                                             "Kosong bila SPV belum mengirim")
    cuaca: str = Field(default="", description="Cuaca hari ini seperti ditulis SPV, mis. 'hujan pukul 15.00-16.30'. Bila SPV tidak "
                                               "menulis, dari chat; kosong bila tidak ada")
    tim: List[Tim] = Field(default_factory=list, description="Per tim, mengikuti laporan SPV")
    catatan: List[str] = Field(default_factory=list, description="Catatan SPV (persis) + catatan penting tambahan dari chat")
    progres: List[str] = Field(default_factory=list, description="Progres/kejadian lain hari ini di luar tim-tim di atas "
                                                                 "(mis. induksi, material datang, dokumen). Kosong bila tidak ada")
    foto: List[FotoKet] = Field(default_factory=list, description="Satu entri untuk SETIAP foto hari ini: tim & aktivitas yang "
                                                                  "sesuai, untuk ditempatkan di bawah tim/aktivitas itu di laporan")
    items: List[Item] = Field(description="Daftar LENGKAP item: semua item lama (status diperbarui) + item baru dari chat hari ini")
    risiko: List[str] = Field(description="Risiko / hal yang bisa menghambat jadwal, maks 4")
    rencana: List[Tugas] = Field(description="Follow up besok per orang sesuai peran (Heri / Nisa / Anang), termasuk item open di "
                                             "bidangnya. Jangan mengulang rencana tim SPV, cukup yang perlu dikejar orang itu")
    keputusan: List[str] = Field(description="Hal yang menunggu keputusan pimpinan (Kelsen / Ko Keni). Kosong bila tidak ada")
    # --- bagian untuk PDF Daily Report ke OWNER (format form "Daily Report" Prosper, bahasa Inggris) ---
    pdf: Optional["PdfOwner"] = Field(default=None, description="Isi PDF Daily Report untuk owner (PT SIP / Adaro)")


class Baris(BaseModel):
    kategori: str = Field(description="Group heading, e.g. 'CIVIL WORK', 'FABRICATION', 'MOBILIZATION', 'HSE', 'MISCELLANEOUS', 'DOCUMENT'")
    deskripsi: str = Field(description="Item description in formal English")
    lokasi: str = Field(default="", description="Tower/area, e.g. 'TP.04', 'LG-2', 'Laydown'. Empty if none")
    status: str = Field(default="", description="'On Going', 'Finished', 'Waiting', 'Continue', 'Clarification', or empty")
    keterangan: str = Field(default="", description="Remarks, short (quantities, progress e.g. '420/640 bars')")


class Orang(BaseModel):
    kelompok: str = Field(description="'Site Office' or 'Site'")
    jabatan: str = Field(description="Role in English, e.g. 'Site Manager', 'HSE Officer', 'Supervisor', 'Skilled Labour (Tim A)'")
    singkat: str = Field(default="", description="Label pendek untuk WhatsApp: 'SM', 'SPV', 'HSE', 'Tim A', 'Tim B', dst.")
    jumlah: int


class Alat(BaseModel):
    nama: str
    jumlah: str = Field(description="e.g. '1 Unit', '2 Set'")


class PdfOwner(BaseModel):
    cuaca: List[str] = Field(description="Exactly 8 values for 00-03,03-06,06-09,09-12,12-15,15-18,18-21,21-24: "
                                         "'Sunny', 'Light Rain', 'Rain' or '' if unknown. Use the reported weather for working hours")
    jam_mulai: str = Field(default="07.00")
    jam_selesai: str = Field(default="17.00")
    lembur: str = Field(default="", description="Overtime hours if any, e.g. '17.00-21.00'")
    manpower: List[Orang]
    alat: List[Alat] = Field(description="Tools/equipment on site relevant today")
    pekerjaan: List[Baris] = Field(description="C. WORKS done today")
    masalah: List[Baris] = Field(description="D. PROBLEMS suitable for owner (documents/drawings, material not arrived, induction, "
                                             "access, weather). NO internal purchasing/payment/price/health details")
    rencana: List[Baris] = Field(description="E. UPCOMING PLAN for tomorrow, by work item (no internal names)")


Laporan.model_rebuild()


class Jawab(BaseModel):
    jenis: str = Field(description="'tanya' bila bertanya/berdiskusi/mengobrol (laporan tidak berubah); "
                                   "'rencana' bila ia memperjelas / menambah rencana kerja besok (dicatat, laporan TIDAK direvisi); "
                                   "'ubah' HANYA bila ia jelas meminta laporan direvisi/dikoreksi atau menutup item open; "
                                   "'konfirmasi' bila TIDAK jelas apakah info itu mau dimasukkan ke daily report atau cuma informasi; "
                                   "'laporan' bila ia minta laporan / daily report / PDF dikeluarkan atau dikirim sekarang; "
                                   "'status' bila ia minta daftar open/pending")
    tanggal: str = Field(default="", description="Bila 'laporan': tanggal laporan yang diminta, YYYY-MM-DD "
                                                 "(hari ini, kemarin, atau tanggal yang disebut). Kosong = hari ini")
    jawaban: str = Field(description="Jawaban singkat untuk pengirim, format WhatsApp. Bila 'ubah': sebutkan apa yang diubah")
    catatan_rencana: List[str] = Field(default_factory=list, description="Bila 'rencana': poin rencana besok yang dicatat, "
                                                                          "garis besar 3-8 kata per poin, sebut tim/PIC bila ada")
    laporan: Optional[Laporan] = Field(default=None, description="Bila 'ubah': laporan LENGKAP yang sudah direvisi. Bila 'tanya': null")


ATURAN = """Anda adalah ENGINEER proyek PT Prosper (Profida Signa Persada) yang memantau grup WhatsApp proyek.
Bahasa Indonesia, gaya engineer lapangan: lugas, spesifik (lokasi, angka, tanggal), tanpa basa-basi.
Grup ini banyak candaan dan bahasa Palembang/Sunda: abaikan candaan & obrolan pribadi; ambil hanya progres, kendala,
kebutuhan material/alat, janji tanggal, keputusan, dan foto progres.
HAL SENSITIF TIDAK BOLEH MASUK LAPORAN (teks grup maupun PDF), walau ada di chat:
- data kesehatan perorangan (hasil MCU, penyakit, follow up dokter per nama): cukup jumlah orang, mis. "5 orang menunggu review dokter";
- password, akun, nomor rekening, nomor HP, NIK/KTP, alamat pribadi, gaji;
- urusan mengubah/mengedit dokumen (MCU, KTP, data pekerja) dan apa pun yang bisa merugikan perusahaan bila dibaca owner;
- harga, nilai kontrak, unit price, margin, pembayaran, BOQ, negosiasi, dan strategi terhadap pihak lain;
- konflik/gosip tentang perusahaan atau orang lain (mis. subkon lain, oknum owner), candaan, dan urusan pribadi.
Bila ragu, jangan dimasukkan. Saat menjawab pertanyaan # pun, jangan membeberkan hal-hal di atas.
Jangan mengarang: bila tidak ada di chat, jangan ditulis.
BAHASA SINGKAT (kecuali isi laporan SPV yang disalin apa adanya): setiap poin (item open, tambahan, risiko, follow up)
cukup GARIS BESAR 3-6 kata, TANPA keterangan, alasan, tanggal, atau penjelasan di belakangnya. Daftar boleh panjang.
PEMBELIAN: setiap permintaan beli/butuh barang di chat (mis. "belikan tangga lipat", "beli lampu sorot", "beli drum")
masuk ke follow up Anang (purchasing), satu baris per barang ("Beli tangga lipat"), dan jadi item open "Beli <barang>"
PIC Anang sampai chat menyebut sudah dibeli/datang."""


def _pengetahuan() -> str:
    return PENGETAHUAN.read_text() if PENGETAHUAN.exists() else ""


def _teks_log(pesan: list) -> str:
    baris = []
    for r in pesan:
        s = f"[{r['waktu']}] {r['nama']}: "
        if r.get("membalas"):
            s += f"(membalas: {r['membalas'][:80]}) "
        if r.get("media"):
            s += f"<{r['media']}> "
        baris.append(s + r.get("teks", ""))
    return "\n".join(baris) or "(tidak ada pesan)"


def daftar_foto(pesan: list) -> list:
    return [r for r in pesan if r.get("foto") and (DIR / r["foto"]).exists()][-MAKS_FOTO:]


def _gambar(pesan: list) -> list:
    import ai as ai_extract
    isi = []
    for n, r in enumerate(daftar_foto(pesan), 1):
        try:
            mime, data = ai_extract.siapkan_gambar(DIR / r["foto"])
        except Exception as e:
            print(f"[engineer] foto dilewati: {e}", flush=True)
            continue
        isi.append({"type": "text", "text": f"Foto #{n} dari {r['nama']} [{r['waktu']}] {r.get('teks', '')}"})
        isi.append({"type": "image", "source": {"type": "base64", "media_type": mime,
                                                 "data": base64.standard_b64encode(data).decode()}})
    return isi


def _teks_rencana(state: dict) -> str:
    return "\n".join(f"- [{r['waktu']}] {r['nama']}: {r['teks']}" for r in state.get("catatan_rencana", [])) or "(tidak ada)"


def _daftar_teks(items: list) -> str:
    return "\n".join(f"{i}. [{it.get('status')}] {it.get('judul')} | PIC {it.get('pic')} | sejak {it.get('sejak')} | {it.get('catatan', '')}"
                     for i, it in enumerate(items, 1)) or "(kosong)"


def analisa(pesan: list, state: dict, sekarang: datetime) -> Laporan:
    import ai as ai_extract
    besok = sekarang + timedelta(days=1)
    sistem = f"""{ATURAN}

Tugas: buat laporan malam untuk pimpinan.
DASAR LAPORAN = pesan "Aktifitas Harian" yang dikirim SPV setiap malam (Tgl, Hari, Cuaca, per tim: Manpower & Aktivitas,
Catatan, Rencana Kerja Besok). IKUTI format dan isinya apa adanya (jangan diringkas atau diubah maknanya), lalu TAMBAHKAN
apa yang Anda temukan di chat & foto hari itu yang belum tertulis di sana (aktivitas_tambahan / rencana_tambahan / catatan).
Bila SPV mengirim lebih dari sekali, pakai yang terakhir. Bila belum ada, kosongkan 'spv' dan susun per tim dari chat.
Angka manpower & cuaca dari SPV juga dipakai untuk PDF.
Tim memakai KODE: Tim A = tim Supri (12 orang), Tim B = tim Suryono/Sogol (15 orang); jangan tulis nama mandor sebagai
nama tim. Manpower PDF diisi lengkap per jabatan dengan 'singkat' (mis. SM 1, SPV 1, HSE 1, Tim A 12, Tim B 15).
Setiap foto (label 'Foto #n') masukkan ke 'foto' dengan tim & aktivitas yang cocok, supaya ditempatkan di bawahnya.
Perbarui daftar OPEN/PENDING: item lama tetap ada kecuali chat/foto
menunjukkan selesai (status 'selesai'); tambahkan item baru. Lalu susun rencana kerja BESOK ({besok:%A %d/%m/%Y})
per orang sesuai perannya di PENGETAHUAN, termasuk follow up item open di bidang masing-masing.
Isi juga 'pdf' (Daily Report untuk OWNER, formal ENGLISH seperti laporan subkon ke maincon): cuaca, jam kerja,
manpower per jabatan, alat, WORKS, PROBLEMS, UPCOMING PLAN. Tanpa nama/tugas internal dan tanpa urusan internal Prosper.
Hari ini: {sekarang:%A %d/%m/%Y %H:%M}.

PENGETAHUAN PROYEK:
{_pengetahuan()}"""
    konten = _gambar(pesan) + [{"type": "text", "text":
        f"DAFTAR OPEN SEBELUMNYA:\n{_daftar_teks(state.get('items', []))}\n\n"
        f"ARAHAN RENCANA BESOK DARI OBROLAN # (WAJIB masuk rencana tim / follow up):\n{_teks_rencana(state)}\n\n"
        f"CHAT GRUP SEJAK LAPORAN TERAKHIR:\n{_teks_log(pesan)}"}]
    lap = ai_extract.tanya_json(sistem, konten, Laporan, max_tokens=20000)
    foto = daftar_foto(pesan)
    for f in lap.foto:                       # nomor foto -> file
        if 1 <= f.no <= len(foto):
            f.file = foto[f.no - 1]["foto"]
    lap.foto = [f for f in lap.foto if f.file]
    return lap


def obrolan(teks: str, nama: str, kutip: str = "") -> Jawab:
    import ai as ai_extract
    state = _baca_state()
    pesan = pesan_sejak(datetime.now() - timedelta(days=2))
    lap = state.get("laporan_terakhir")
    sistem = f"""{ATURAN}

Seseorang berbicara langsung ke Anda (pesan diawali #). Tangkap MAKSUDNYA dengan cerdas, walau ditulis singkat,
salah ketik, atau bahasa daerah:
- Bila ia bertanya/berdiskusi: jenis='tanya', jawab singkat (maks ~10 baris) dari data di bawah. Bila datanya tidak ada, katakan.
- Bila ia minta laporan harian / daily report / PDF dikeluarkan (mis. "#daily report hari ini", "#laporan kemarin",
  "#kirim pdf tgl 14"): jenis='laporan', isi 'tanggal'; jawaban cukup satu kalimat pendek. Jangan isi 'laporan'.
- Bila ia minta daftar yang masih open/pending: jenis='status'.
- Bila ia mengobrol atau memperjelas RENCANA BESOK (mis. "#besok tim A fokus LG-2 dulu", "#anang besok ke SIP ya",
  "#gimana kalau bobok pancang pagi"): ini BUKAN revisi laporan. Jenis='rencana' bila ada rencana/arahan untuk dicatat
  (isi 'catatan_rencana'), atau 'tanya' bila hanya diskusi. Jawab singkat seperti rekan kerja, sebut apa yang dicatat.
  Catatan rencana dipakai di laporan malam berikutnya; laporan yang sudah terkirim TIDAK diubah dan tidak dikirim ulang.
- 'ubah' HANYA bila ia jelas meminta laporan diubah (mis. "#revisi …", "#koreksi laporan …", "#tambahkan ke laporan …",
  "#hapus dari laporan …") atau menyatakan item open sudah selesai/close: kembalikan laporan LENGKAP yang sudah direvisi
  (semua bagian) dan jawaban singkat yang menyebut apa yang diubah. Item yang selesai beri status 'selesai'.
- Bila ia memberi info progres/kejadian dan TIDAK jelas apakah mau dimasukkan ke daily report atau cuma informasi:
  jenis='konfirmasi', jawaban berupa pertanyaan singkat, mis. "Mau saya masukkan ke daily report, atau cuma informasi?"
  Jangan mengubah apa pun dulu. Bila pesan sudah berisi jawaban atas pertanyaan itu (lihat 'JAWABAN KONFIRMASI'),
  ikuti: "masukkan/ya/laporan" -> 'ubah'; "info saja/tidak" -> 'rencana' atau 'tanya'. Jangan bertanya dua kali.
Pimpinan (Kelsen, Ko Keni) paling berwenang: instruksinya langsung diterapkan.
Hari ini: {datetime.now():%A %Y-%m-%d %H:%M}. Laporan yang sudah ada: {', '.join(tanggal_laporan()[-10:]) or '(belum ada)'}.

PENGETAHUAN PROYEK:
{_pengetahuan()}

LAPORAN TERAKHIR (JSON):
{json.dumps(lap, ensure_ascii=False) if lap else '(belum ada laporan; susun dari daftar open di bawah bila perlu mengubah)'}

ARAHAN RENCANA BESOK YANG SUDAH DICATAT:
{_teks_rencana(state)}

DAFTAR OPEN SAAT INI:
{_daftar_teks(state.get('items', []))}

CHAT 2 HARI TERAKHIR:
{_teks_log(pesan[-300:])}"""
    isi = f"{nama}: {teks}" + (f"\n(membalas pesan: {kutip[:1500]})" if kutip else "")
    return ai_extract.tanya_json(sistem, isi, Jawab, max_tokens=20000)


# ---------------------------------------------------------------- format
def _hari(sejak: str, sekarang: datetime) -> int:
    try:
        return max(0, (sekarang.date() - datetime.strptime(sejak[:10], "%Y-%m-%d").date()).days)
    except ValueError:
        return 0


PISAH = "\n<<<pesan-2>>>\n"      # pemisah pesan: (1) aktivitas hari ini + PDF, (2) rencana besok, (3) catatan engineer + follow up


def bagian_laporan(teks: str) -> list:
    # laporan tersimpan dari format lama (2 pesan): catatan engineer masih menempel di rencana besok
    teks = re.sub(r"\n━+\n(?=\*🛠️ CATATAN ENGINEER)", lambda m: PISAH, teks)
    teks = teks.replace("_Balas dengan # untuk revisi / tutup item_", "")      # petunjuk lama, sudah tidak dipakai
    return [x.strip() for x in teks.split(PISAH.strip()) if x.strip()]


HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]


def teks_status(items: list, sekarang: datetime = None, catatan: bool = False) -> str:
    """Satu baris pendek per item: judul · PIC. Pending ditampilkan sebagai open; tanpa umur hari."""
    baris = []
    for i, it in enumerate(items, 1):
        cat = it.get("catatan", "")
        cat = f" ({cat[:45].rstrip()}{'…' if len(cat) > 45 else ''})" if catatan and cat else ""
        baris.append(f"{i}. 🔴 {it.get('judul')} · {it.get('pic')}{cat}")
    return "\n".join(baris) or "Tidak ada item open 🟢"


def teks_manpower(lap) -> str:
    """Total sama dengan PDF (A. MANPOWER), mis. '👷 Manpower: 30 org (Site Office 3 · Site 27)'."""
    if lap.pdf and lap.pdf.manpower:
        rinci = {}
        for o in lap.pdf.manpower:
            k = o.singkat or o.jabatan
            rinci[k] = rinci.get(k, 0) + o.jumlah
        return "\n".join([f"👷 *Manpower: {sum(rinci.values())} org*"] + [f"• {n} {k}" if not k.lower().startswith("tim")
                                                                           else f"• {k} {n}" for k, n in rinci.items()])
    bagian = []
    for t in lap.tim:
        m = re.search(r"\d+", t.manpower or "")
        if m:
            bagian.append((t.nama, int(m.group())))
    if not bagian:
        return "👷 *Manpower:* -"
    return "\n".join([f"👷 *Manpower: {sum(n for _, n in bagian)} org*"] + [f"• {a} {n}" for a, n in bagian])


def format_laporan(lap: Laporan, items: list, sekarang: datetime, revisi: bool = False) -> str:
    besok = sekarang + timedelta(days=1)
    s = ["*Aktifitas Harian*" + (" _(REVISI)_" if revisi else ""), f"_Tgl : {sekarang:%d/%m/%Y}_",
         f"_Hari : {HARI[sekarang.weekday()]}_", f"_Cuaca : {lap.cuaca or '-'}_", ""]
    s += [teks_manpower(lap)]
    s += ([] if lap.spv else ["_❗ Laporan SPV belum masuk, disusun dari chat_"]) + [""]
    for t in lap.tim:
        s += [f"_*{t.nama}*_", f"* Manpower : {t.manpower or '-'}", "* Aktivitas :"]
        s += [f"{i}. {x}" for i, x in enumerate(t.aktivitas, 1)] + [f"◦ {x}" for x in t.aktivitas_tambahan]
        nf = [f for f in lap.foto if f.tampil and f.tim.lower() == t.nama.lower()]
        s += ([f"📷 {len(nf)} foto: " + "; ".join(dict.fromkeys(f.aktivitas for f in nf))] if nf else []) + [""]
    if lap.progres:
        s += ["_*Lainnya*_"] + [f"◦ {x}" for x in lap.progres] + [""]
    if lap.catatan:
        s += ["Catatan :"] + [f"* {x}" for x in lap.catatan] + [""]
    rencana_tim = []
    for t in lap.tim:
        if t.rencana or t.rencana_tambahan:
            rencana_tim += [f"_*{t.nama}*_"] + [f"* {x}" for x in t.rencana] + [f"◦ {x}" for x in t.rencana_tambahan] + [""]
    s += [PISAH, f"*📅 RENCANA KERJA BESOK · {HARI[besok.weekday()]} {besok:%d/%m}*", ""] + (rencana_tim or ["_Belum ada rencana_", ""])
    s += [PISAH, "*🛠️ CATATAN ENGINEER*", ""]
    s += [f"*🔴 OPEN ({len(items)})*", teks_status(items, sekarang), ""]
    selesai = [it.judul for it in lap.items if it.status == "selesai"]
    if selesai:
        s += ["*🟢 SELESAI*"] + [f"• {x}" for x in selesai] + [""]
    if lap.risiko:
        s += ["*⛔ RISIKO*"] + [f"• {x}" for x in lap.risiko] + [""]
    s += ["*🔵 FOLLOW UP*"]
    for t in lap.rencana:
        s += ["", f"*{t.nama}*"] + [f"{i}. {x}" for i, x in enumerate(t.tugas, 1)]
    if lap.keputusan:
        s += ["", "*❓ PERLU KEPUTUSAN*"] + [f"• {x}" for x in lap.keputusan]
    return "\n".join(s)


# ---------------------------------------------------------------- laporan
def tujuan() -> list:
    return [LAPOR_KE] if LAPOR_KE else sorted(GRUP)


def simpan_laporan(lap: Laporan, sekarang: datetime, pesan: list = None, revisi: bool = False, sementara: bool = False):
    """Simpan state + teks + PDF. Hasil: (teks, path_pdf atau None)."""
    with _LOCK:
        state = _baca_state()
        lama = {f.get("no"): f.get("file") for f in (state.get("laporan_terakhir") or {}).get("foto") or []}
        for f in lap.foto:                   # revisi dari AI: file foto tetap dari laporan sebelumnya
            f.file = f.file if f.file and (DIR / f.file).exists() else (lama.get(f.no) or "")
        lap.foto = [f for f in lap.foto if f.file]
        items = [it.model_dump() for it in lap.items if it.status != "selesai"]
        tutup = [dict(it.model_dump(), tanggal=f"{sekarang:%Y-%m-%d %H:%M}") for it in lap.items if it.status == "selesai"]
        state.setdefault("ditutup", []).extend(tutup)
        state.update(items=items, laporan_terakhir=lap.model_dump(), disetujui="")   # isi berubah = perlu disetujui ulang
        if not revisi and not sementara:     # laporan sementara (diminta sebelum jam laporan) tidak memajukan batas chat
            state.update(terakhir=f"{sekarang:%Y-%m-%d %H:%M}", tanggal_laporan=f"{sekarang:%Y-%m-%d}", catatan_rencana=[])
        _tulis_state(state)
    tgl = datetime.strptime((f"{sekarang:%Y-%m-%d}" if sementara else state.get("tanggal_laporan")) or f"{sekarang:%Y-%m-%d}", "%Y-%m-%d")
    teks = format_laporan(lap, items, tgl, revisi)
    d = DIR / "laporan"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{tgl:%Y-%m-%d}{'-sementara' if sementara else ''}.txt").write_text(teks)
    return teks, buat_pdf(lap, items, tgl, pesan, tandatangan=TTD_OTOMATIS)


def buat_pdf(lap: Laporan, items: list, tgl: datetime, pesan: list = None, tandatangan: bool = False):
    """PDF draft (tanpa tanda tangan) atau final (bertanda tangan, hanya setelah #ok dari ENGINEER_PENYETUJU)."""
    try:
        import engineer_pdf
        if pesan is None:
            pesan = [r for r in pesan_sejak(tgl - timedelta(hours=3)) if r["waktu"].startswith(f"{tgl:%Y-%m-%d}")]
        nama = f"Daily Report {tgl:%Y-%m-%d}" + ("" if tandatangan else " (DRAFT)") + ".pdf"
        return engineer_pdf.buat(lap, items, tgl, [r for r in pesan if r.get("foto")], DIR, DIR / "laporan" / nama,
                                 tandatangan=tandatangan)
    except Exception as e:
        print(f"[engineer] PDF gagal: {e}", flush=True)
        return None


def setujui(nomor: str, nama: str):
    """#ok dari penyetuju: buat ulang PDF laporan terakhir dengan tanda tangan. Hasil: (pesan, pdf)."""
    if not PENYETUJU:
        return "Nomor penyetuju (ENGINEER_PENYETUJU) belum diisi, jadi laporan belum bisa ditandatangani.", None
    if nomor not in PENYETUJU:
        print(f"[engineer] #ok ditolak dari {nama} id={nomor} (isi id ini ke ENGINEER_PENYETUJU bila dia PM)", flush=True)
        return "Maaf, hanya PM yang bisa menyetujui dan menandatangani daily report.", None
    with _LOCK:
        state = _baca_state()
        lap = state.get("laporan_terakhir")
        if not lap:
            return "Belum ada laporan untuk disetujui.", None
        state["disetujui"] = f"{datetime.now():%Y-%m-%d %H:%M} oleh {nama}"
        _tulis_state(state)
    tgl = datetime.strptime(state.get("tanggal_laporan") or f"{datetime.now():%Y-%m-%d}", "%Y-%m-%d")
    pdf = buat_pdf(Laporan(**lap), state.get("items", []), tgl, tandatangan=True)
    return f"✅ Daily Report {tgl:%d/%m/%Y} disetujui dan ditandatangani PM.", pdf


def kirim_laporan(teks: str, pdf, reply_to=None):
    """Pesan 1: aktivitas hari ini + PDF. Pesan 2: rencana besok. Pesan 3: catatan engineer + follow up."""
    wb = _bridge()
    bagian = bagian_laporan(teks)
    if pdf:
        import drive
        link = drive.upload(Path(pdf))
        if link:
            bagian[0] = bagian[0].rstrip() + f"\n\n📁 Drive: {link}"
    for chat in tujuan():
        wb.kirim_teks(chat, bagian[0], reply_to if chat in GRUP else None)
        if pdf:
            kirim_pdf(chat, pdf)
        for b in bagian[1:]:
            wb.kirim_teks(chat, b)


def kirim_pdf(chat: str, pdf: Path):
    wb = _bridge()
    wb.waha_post("/api/sendFile", {"session": wb.SESSION, "chatId": chat, "caption": pdf.stem,
                                   "file": {"mimetype": "application/pdf", "filename": pdf.name,
                                            "data": base64.b64encode(pdf.read_bytes()).decode()}})


def tanggal_laporan() -> list:
    d = DIR / "laporan"
    return sorted({f.stem[:10] for f in d.glob("20??-??-??*.txt")}) if d.exists() else []


def _sebelum_jam(t: datetime) -> bool:
    jam, menit = (int(x) for x in JAM.split(":"))
    return (t.hour, t.minute) < (jam, menit)


def laporan_tanggal(tgl: str):
    """Laporan yang sudah tersimpan untuk tanggal itu: (teks, pdf) atau (None, None)."""
    d = DIR / "laporan"
    txt = next((f for f in (d / f"{tgl}.txt", d / f"{tgl}-sementara.txt") if f.exists()), None)
    if not txt:
        return None, None
    pdf = sorted(d.glob(f"Daily Report {tgl}*.pdf"), key=lambda f: ("DRAFT" in f.name, -f.stat().st_mtime))
    return txt.read_text(), (pdf[0] if pdf else None)


def keluarkan_laporan(tgl: str = ""):
    """Permintaan '#daily report ...': hari ini = susun sekarang (sementara bila sebelum jam laporan); tanggal lain = kirim ulang."""
    hari_ini = f"{datetime.now():%Y-%m-%d}"
    tgl = (tgl or hari_ini)[:10]
    if tgl == hari_ini and not (DIR / "laporan" / f"{tgl}.txt").exists():
        sementara = _sebelum_jam(datetime.now())
        teks, pdf = buat_laporan(kirim=False, sementara=sementara)
        if sementara:
            teks = f"_(Laporan sementara s/d {datetime.now():%H:%M}. Laporan final tetap dikirim jam {JAM}.)_\n\n" + teks
        return teks, pdf
    return laporan_tanggal(tgl)


def buat_laporan(kirim: bool = True, sementara: bool = False, sejak: datetime = None):
    sekarang = datetime.now()
    state = _baca_state()
    try:
        sejak = sejak or datetime.strptime(state.get("terakhir", ""), "%Y-%m-%d %H:%M")
    except ValueError:
        sejak = sekarang - timedelta(days=1)
    pesan = pesan_sejak(sejak)
    lap = analisa(pesan, state, sekarang)
    teks, pdf = simpan_laporan(lap, sekarang, pesan, sementara=sementara)
    if kirim:
        kirim_laporan(teks, pdf)
    return teks, pdf


def _penjadwal():
    jam, menit = (int(x) for x in JAM.split(":"))
    while True:
        try:
            now = datetime.now()
            if (now.hour, now.minute) >= (jam, menit) and not (DIR / "laporan" / f"{now:%Y-%m-%d}.txt").exists():
                print(f"[engineer] membuat laporan malam {now:%Y-%m-%d %H:%M}", flush=True)
                buat_laporan()
        except Exception as e:
            print(f"[engineer] laporan malam gagal: {e}", flush=True)
            time.sleep(600)     # coba lagi 10 menit kemudian, jangan memanggil AI terus-menerus
        time.sleep(30)


def mulai():
    if GRUP:
        threading.Thread(target=_penjadwal, daemon=True).start()
        print(f"[engineer] aktif untuk {len(GRUP)} grup, laporan jam {JAM} ke {', '.join(tujuan())}", flush=True)


# ---------------------------------------------------------------- perintah
def _bridge():
    import wa
    return wa


def pesan_galat(e: Exception) -> str:
    """Pesan error yang jelas untuk grup (tanpa detail teknis/rahasia)."""
    t = str(e).lower()
    if "credit balance" in t or "billing" in t:
        return "⚠️ Kredit AI (Anthropic) habis, bot belum bisa menjawab. Mohon isi saldo dulu, lalu ulangi pesannya."
    if "authentication" in t or "api key" in t or "401" in t:
        return "⚠️ Kunci API AI tidak valid. Mohon cek ANTHROPIC_API_KEY di server."
    if "overloaded" in t or "529" in t or "rate" in t or "429" in t:
        return "⚠️ Layanan AI sedang sibuk. Coba lagi beberapa menit lagi."
    return "⚠️ Maaf, sedang ada gangguan. Coba lagi sebentar."


def simpan_konfirmasi(chat: str, teks: str, nama: str):
    with _LOCK:
        state = _baca_state()
        state.setdefault("konfirmasi", {})[chat] = {"teks": teks, "nama": nama, "waktu": f"{datetime.now():%Y-%m-%d %H:%M}"}
        _tulis_state(state)


def ambil_konfirmasi(chat: str):
    """Pertanyaan 'masukkan ke daily report?' yang masih menunggu jawaban (maks 2 jam), lalu dihapus."""
    with _LOCK:
        state = _baca_state()
        k = (state.get("konfirmasi") or {}).pop(chat, None)
        if k is not None:
            _tulis_state(state)
    if k and datetime.now() - datetime.strptime(k["waktu"], "%Y-%m-%d %H:%M") <= timedelta(hours=2):
        return k
    return None


def catat_rencana(poin: list, nama: str):
    """Arahan rencana besok dari obrolan #: disimpan, dipakai laporan malam berikutnya (laporan terkirim tidak direvisi)."""
    with _LOCK:
        state = _baca_state()
        waktu = f"{datetime.now():%Y-%m-%d %H:%M}"
        state.setdefault("catatan_rencana", []).extend({"waktu": waktu, "nama": nama, "teks": p} for p in poin if p.strip())
        _tulis_state(state)


def perintah(chat: str, teks: str, nama: str, reply_to=None, kutip: str = "", nomor: str = ""):
    wb = _bridge()
    t = teks.strip()
    m = re.match(r"^#\s*(\w+)\s*(.*)$", t, re.S)
    kata, sisa = (m.group(1).lower(), m.group(2).strip()) if m else ("", t.lstrip("#").strip())
    try:
        if kata == "status" and not sisa:
            wb.kirim_teks(chat, "*🔴 OPEN*\n" + teks_status(_baca_state().get("items", []), catatan=True), reply_to)
        elif kata == "selesai" and re.match(r"\d+\b", sisa):
            n = re.match(r"(\d+)\s*(.*)", sisa, re.S)
            with _LOCK:
                state = _baca_state()
                items = state.get("items", [])
                if not (1 <= int(n.group(1)) <= len(items)):
                    balas = f"Nomor tidak ada di daftar (1-{len(items)})."
                else:
                    it = items.pop(int(n.group(1)) - 1)
                    state.setdefault("ditutup", []).append(dict(it, oleh=nama, tanggal=f"{datetime.now():%Y-%m-%d %H:%M}",
                                                                 catatan_tutup=n.group(2)))
                    _tulis_state(state)
                    balas = f"✅ Ditutup: {it['judul']}\nSisa {len(items)} item open."
            wb.kirim_teks(chat, balas, reply_to)
        elif kata in ("ok", "oke", "setuju", "approve", "approved", "acc") and len(sisa) < 40 and not TTD_OTOMATIS:
            pesan, pdf = setujui(nomor, nama)
            wb.kirim_teks(chat, pesan, reply_to)
            if pdf:
                for tj in tujuan():
                    kirim_pdf(tj, pdf)
        elif kata == "laporan" and not sisa:
            wb.kirim_teks(chat, "Sedang menyusun laporan…", reply_to)
            teks_lap, pdf = keluarkan_laporan()
            kirim_laporan(teks_lap, pdf)
            if chat not in tujuan():
                wb.kirim_teks(chat, "Laporan sudah dikirim.", reply_to)
        else:
            isi = t.lstrip("#").strip() or "halo"
            tunda = ambil_konfirmasi(chat)
            if tunda:      # pesan ini menjawab "masukkan ke daily report atau cuma informasi?"
                isi = f"{tunda['teks']}\n(JAWABAN KONFIRMASI dari {nama} atas pertanyaan 'masukkan ke daily report atau cuma informasi?': {isi})"
            j = obrolan(isi, nama, kutip)
            if j.jenis == "konfirmasi" and tunda:
                j.jenis = "tanya"          # jangan bertanya dua kali
            if j.jenis == "konfirmasi":
                simpan_konfirmasi(chat, isi, nama)
                wb.kirim_teks(chat, j.jawaban or "Mau saya masukkan ke daily report, atau cuma informasi?", reply_to)
                return
            if j.jenis == "laporan":
                wb.kirim_teks(chat, j.jawaban or "Sedang menyusun laporan…", reply_to)
                teks_lap, pdf = keluarkan_laporan(j.tanggal)
                if teks_lap:
                    kirim_laporan(teks_lap, pdf)
                else:
                    ada = ", ".join(tanggal_laporan()[-7:]) or "belum ada"
                    wb.kirim_teks(chat, f"Laporan tanggal {j.tanggal} tidak ada. Laporan yang tersedia: {ada}.", reply_to)
            elif j.jenis == "status":
                wb.kirim_teks(chat, "*🔴 OPEN*\n" + teks_status(_baca_state().get("items", []), catatan=True), reply_to)
            elif j.jenis == "rencana":
                if j.catatan_rencana:
                    catat_rencana(j.catatan_rencana, nama)
                wb.kirim_teks(chat, j.jawaban, reply_to)
            elif j.jenis == "ubah" and j.laporan:
                teks_lap, pdf = simpan_laporan(j.laporan, datetime.now(), revisi=True)
                wb.kirim_teks(chat, j.jawaban, reply_to)
                kirim_laporan(teks_lap, pdf)
            else:
                wb.kirim_teks(chat, j.jawaban, reply_to)
    except Exception as e:
        print(f"[engineer] perintah gagal: {e}", flush=True)
        wb.kirim_teks(chat, pesan_galat(e), reply_to)


def nomor_pengirim(p: dict) -> str:
    x = p.get("participant") or (p.get("_data") or {}).get("author") or p.get("from", "")
    x = x.get("_serialized", "") if isinstance(x, dict) else str(x)
    return re.sub(r"\D", "", x.split("@")[0].split(":")[0])


def urus(p: dict) -> bool:
    """Dipanggil untuk setiap pesan masuk. True = pesan milik bot engineer."""
    chat = p.get("from", "")
    teks = (p.get("body") or "").strip()
    if chat in GRUP:
        if p.get("hasMedia"):
            threading.Thread(target=_simpan_foto, args=(p,), daemon=True).start()
        else:
            catat(p)
        if teks.startswith("#") and teks.lower() != "#id":
            threading.Thread(target=perintah, args=(chat, teks, nama_pengirim(p), p.get("id"), _bridge().teks_kutipan(p), nomor_pengirim(p)),
                             daemon=True).start()
        return teks.lower() != "#id"
    if LAPOR_KE and chat == LAPOR_KE and teks.startswith("#") and GRUP:
        threading.Thread(target=perintah, args=(chat, teks, nama_pengirim(p), p.get("id"), _bridge().teks_kutipan(p), nomor_pengirim(p)),
                         daemon=True).start()
        return True
    return False
