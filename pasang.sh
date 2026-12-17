#!/usr/bin/env bash
# Pasang / perbarui bot ENGINEER di server yang sama dengan bot voucher. Jalankan:  sudo bash /opt/prosper-engineer/pasang.sh
# Tidak mengubah apa pun di /opt/prosper-voucher (hanya MEMBACA .env-nya untuk API key).
# Syarat: nomor bot sudah dimasukkan ke grup "PROSPER - ADARO".
set -euo pipefail
cd "$(dirname "$0")"
V=/opt/prosper-voucher/.env
NAMA_GRUP="${NAMA_GRUP:-ADARO}"
ambil() { grep -m1 "^$1=" "$2" 2>/dev/null | cut -d= -f2- || true; }

# 1. .env (sekali saja; isi lama dipertahankan)
if [ ! -f .env ]; then
  {
    echo "ANTHROPIC_API_KEY=$(ambil ANTHROPIC_API_KEY $V)"
    echo "WAHA_API_KEY=$(ambil WAHA_API_KEY $V)"
    echo "ENGINEER_TOKEN=$(openssl rand -hex 16)"
    echo "GRUP_ENGINEER="
    echo "ENGINEER_JAM=21:00"
    echo "CLAUDE_MODEL=claude-opus-5-5"
    echo "ENGINEER_TTD_OTOMATIS=1"
  } > .env
  chmod 600 .env
fi

sed -i 's/^CLAUDE_MODEL=claude-sonnet-5-5$/CLAUDE_MODEL=claude-opus-5-5/' .env   # laporan & follow up memakai Opus

# 2. jaringan docker milik stack voucher (agar bisa bicara dengan WAHA)
NET=$(docker network ls --format '{{.Name}}' | grep -m1 '^prosper-voucher' || true)
[ -n "$NET" ] || { echo "GAGAL: jaringan docker bot voucher tidak ditemukan (docker network ls)."; exit 1; }
# nama jaringan disimpan di .env (docker-compose.yml tidak diubah, supaya update otomatis dari Git tidak tertahan)
if grep -q '^VOUCHER_NET=' .env; then sed -i "s/^VOUCHER_NET=.*/VOUCHER_NET=$NET/" .env; else echo "VOUCHER_NET=$NET" >> .env; fi

# 3. jalankan
docker compose up -d --build
for i in $(seq 30); do curl -sf http://127.0.0.1:8100/health >/dev/null && break; sleep 2; done

# 4. ID grup otomatis (cari grup yang namanya memuat ADARO)
if [ -z "$(ambil GRUP_ENGINEER .env)" ]; then
  HASIL=$(docker compose exec -T engineer python impor_riwayat.py --cari-grup "$NAMA_GRUP" </dev/null || true)
  echo "$HASIL"
  GID=$(echo "$HASIL" | grep -m1 -i 'PROSPER - ADARO' | cut -f1)
  [ -n "$GID" ] || GID=$(echo "$HASIL" | head -1 | cut -f1)
  [ -n "$GID" ] || { echo "GAGAL: grup $NAMA_GRUP tidak ditemukan. Masukkan nomor bot ke grup itu, lalu jalankan perintah ini lagi."; exit 1; }
  sed -i "s/^GRUP_ENGINEER=.*/GRUP_ENGINEER=$GID/" .env
  docker compose up -d
  for i in $(seq 30); do curl -sf http://127.0.0.1:8100/health >/dev/null && break; sleep 2; done
fi
echo "Grup engineer: $(ambil GRUP_ENGINEER .env)"

# 5. tambahkan webhook bot engineer ke sesi WAHA (webhook bot voucher tidak disentuh)
set -a; . ./.env; set +a
H="X-Api-Key: $WAHA_API_KEY"; U=http://127.0.0.1:3000/api/sessions/default
if ! curl -s -H "$H" $U | grep -q prosper-engineer; then
  curl -s -H "$H" $U | python3 -c 'import json,sys,os
s=json.load(sys.stdin); c=s.get("config") or {}
w=[x for x in c.get("webhooks") or [] if "prosper-engineer" not in x.get("url","")]
w.append({"url":"http://prosper-engineer:8000/waha/"+os.environ["ENGINEER_TOKEN"],"events":["message"]})
c["webhooks"]=w; print(json.dumps({"config":c}))' > /tmp/sesi-engineer.json
  curl -s -X PUT -H "$H" -H "Content-Type: application/json" $U -d @/tmp/sesi-engineer.json >/dev/null
  rm -f /tmp/sesi-engineer.json
  for i in $(seq 30); do curl -s -H "$H" $U | grep -q '"WORKING"' && break; sleep 2; done
fi
curl -s -H "$H" $U | python3 -c 'import json,sys;s=json.load(sys.stdin);print("WhatsApp:",s.get("status"),"| webhook engineer:", any("prosper-engineer" in x.get("url","") for x in (s.get("config") or {}).get("webhooks") or []))'

# 6. baca percakapan lama + susun laporan susulan (TIDAK dikirim ke grup)
docker compose exec -T engineer python impor_riwayat.py --laporan </dev/null
echo
echo "SELESAI. Bot engineer aktif. Ketik #status di grup ADARO untuk mencoba, #laporan untuk mengirim laporan ke grup."
