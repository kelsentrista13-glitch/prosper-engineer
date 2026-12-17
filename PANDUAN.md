# Bot ENGINEER PROSPER (berdiri sendiri)

Memantau grup proyek (mis. PROSPER - ADARO): mencatat semua chat & foto, hanya merespons pesan berawalan `#`,
dan setiap 21.00 WIB mengirim ke grup laporan + rencana kerja besok per orang (Heri / Nisa / Anang) + PDF Daily Report dengan foto.

**Terpisah dari bot voucher:** folder, container, kode, dan data sendiri (`/opt/prosper-engineer`).
Tidak ada satu file pun di `/opt/prosper-voucher` yang diubah. Yang dipakai bersama hanya nomor WhatsApp bot (WAHA).

## Cara jalan berdampingan
WAHA (gateway WhatsApp) mengirim setiap pesan ke bot voucher lewat webhook global yang sudah ada.
Kita **menambah satu webhook lagi** di sesi WAHA yang mengarah ke bot engineer. Hasilnya:
- Bot voucher tetap menerima semua pesan seperti biasa dan tetap mengabaikan grup ADARO (tidak ada di GRUP_ID).
- Bot engineer hanya mengurus grup di GRUP_ENGINEER dan mengabaikan grup voucher.
- Bila bot engineer mati/error, bot voucher tidak terpengaruh.

## Pasang (sekali, satu perintah)
Syarat: nomor bot sudah dimasukkan ke grup PROSPER - ADARO. Dari Terminal Mac (zip ada di Downloads):
```
scp -i ~/.ssh/prosper_baru.pem ~/Downloads/prosper-engineer.zip ubuntu@15.232.150.251:/tmp/ && ssh -i ~/.ssh/prosper_baru.pem ubuntu@15.232.150.251 'sudo python3 -m zipfile -e /tmp/prosper-engineer.zip /opt/ && sudo bash /opt/prosper-engineer/pasang.sh'
```
`pasang.sh` melakukan semuanya:
1. membuat `.env` (API key disalin dari `/opt/prosper-voucher/.env`, token baru acak);
2. menyesuaikan nama jaringan docker bot voucher;
3. `docker compose up -d --build`;
4. mencari ID grup ADARO sendiri lewat WAHA (tidak perlu `#id`);
5. menambah webhook bot engineer di sesi WAHA (webhook bot voucher tidak disentuh; WhatsApp tersambung ulang beberapa detik tanpa scan QR);
6. membaca percakapan lama (`impor_riwayat.py`) lalu menyusun laporan susulan yang **tidak** dikirim ke grup.
Aman dijalankan ulang (untuk update): `.env` dan data lama dipertahankan.

## Update otomatis dari GitHub
Sekali saja (setelah PR pertama di-Merge): `sudo bash /opt/prosper-engineer/deploy/pasang_git.sh`.
Skrip membuat deploy key baca-saja (ditambahkan di GitHub > Settings > Deploy keys), menjadikan folder ini checkout Git
dari `main`, lalu memasang cron `deploy/update_otomatis.sh` tiap 2 menit. Sesudahnya: Merge PR = terpasang di server.
Log: `/var/log/prosper-engineer-update.log` (SELESAI / GAGAL / DITAHAN).

## Percakapan lama
- `riwayat/` berisi export chat WhatsApp (teks saja; password/email sudah disamarkan). Export baru (.txt atau .zip) cukup ditaruh di sini lalu jalankan `docker compose exec engineer python impor_riwayat.py`.
- WAHA hanya bisa membaca pesan sejak nomor bot masuk grup; foto lama sering sudah tidak bisa diunduh.
- Pesan yang sudah ada di log dilewati, jadi aman diulang.

## Cara pakai di grup
Tidak ada kata perintah yang wajib: setiap pesan berawalan `#` dibaca AI dan langsung dijalankan, mis. `#daily report hari ini`, `#laporan kemarin`, `#apa yang masih open`, `#revisi TP4 sudah selesai`. Laporan yang diminta sebelum jam 21.00 dikirim sebagai laporan *sementara*; laporan final tetap keluar jam 21.00.

| Pesan | Hasil |
|---|---|
| `#status` | daftar item open / pending |
| `#selesai 3` | tutup item nomor 3 |
| `#laporan` | buat laporan + PDF sekarang |
| reply laporan dengan `#revisi ...` / `#tambahkan ...` | AI menangkap maksudnya, kirim laporan REVISI + PDF baru |
| `#<pertanyaan>` | dijawab dari catatan grup |

## Mematikan
`cd /opt/prosper-engineer && docker compose down`, lalu hapus webhook engineer dari sesi WAHA (PUT dengan `"webhooks": []`).

## PDF Daily Report (untuk owner)
- Format mengikuti form Daily Report Pungut: kop logo, Day/Date, Work, Contractor, WEATHER per 3 jam + jam kerja,
  A MANPOWER, B TOOLS/MATERIALS, C WORKS, D PROBLEMS, E UPCOMING PLAN, kolom tanda tangan, lalu halaman foto.
- Bahasa Inggris, tanpa tugas/nama internal. Tugas Heri/Nisa/Anang hanya ada di laporan teks grup.
- Logo: `logo-msw.png` (owner, AlamTri/MSW), `logo-kso.png` (KSO SIP-AMA), `logo-prosper.png`. Ganti file untuk mengganti logo.
- Tanda tangan diatur lewat ENGINEER_TTD. Contoh default:
  `Approved by|KSO PT SIP - PT AMA|:Site Engineer,:Construction Manager;Prepared by|PROSPER|Anang Prabowo:Site Manager,Kelsen Trista:PM`
- Tanda tangan PM (`ttd-kelsen-trista.png`) dibubuhkan otomatis di setiap daily report (ENGINEER_TTD_OTOMATIS=1).
  Opsi: ENGINEER_TTD_OTOMATIS=0 = PDF DRAFT dulu, tanda tangan baru muncul setelah PM membalas `#ok`.
- Hal sensitif (kesehatan per orang, akun/password, rekening/KTP, edit dokumen, harga/pembayaran, konflik, candaan)
  tidak pernah dimasukkan ke laporan teks maupun PDF.
- Disimpan di VPS: `output/engineer/laporan/Daily Report YYYY-MM-DD.pdf` dan dikirim ke grup.
- Membuat PDF tidak memakai token AI. Token hanya untuk analisa malam (1x sehari) dan setiap pesan `#`.

## File
- `pengetahuan-engineer.md` : pengetahuan proyek & peran orang. Edit bila ada yang berubah.
- `engineer_awal.json` : daftar open awal dari export chat (dipakai sekali).
- `output/` : log chat, foto, `open.json`, `laporan/` (txt + PDF).
