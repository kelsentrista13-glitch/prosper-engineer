#!/usr/bin/env bash
# Update otomatis bot engineer dari GitHub (dipanggil cron tiap 2 menit, sebagai root).
# Hanya bertindak bila ada commit baru di origin/main (artinya PR sudah di-Merge).
# Tidak pernah menyentuh .env, output/, riwayat/ atau ttd-*.png (semuanya di-.gitignore).
set -u
export PATH=${PROSPER_PATH:-/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin}
DIR=${ENGINEER_DIR:-/opt/prosper-engineer}
LOCK=${ENGINEER_LOCK:-/run/prosper-engineer-update.lock}
GAGAL=${ENGINEER_GAGAL:-/var/lib/prosper-engineer-update.gagal}   # commit yang gagal dipasang, tidak dicoba ulang
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*"; }

exec 9>"$LOCK"
flock -n 9 || exit 0          # update sebelumnya masih berjalan
cd "$DIR" || { log "GAGAL: folder $DIR tidak ada"; exit 1; }

git fetch -q origin main || { log "GAGAL: git fetch (cek koneksi / deploy key)"; exit 1; }
LAMA=$(git rev-parse HEAD)
BARU=$(git rev-parse origin/main)
[ "$LAMA" = "$BARU" ] && exit 0
[ -f "$GAGAL" ] && [ "$(cat "$GAGAL")" = "$BARU" ] && exit 0

# Ada file kode yang diubah manual di VPS: jangan ditimpa, minta dicek dulu.
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  log "DITAHAN: ada perubahan manual di VPS, update ${BARU:0:7} tidak dipasang. Cek: git status"
  exit 1
fi

log "Update ${LAMA:0:7} -> ${BARU:0:7}: $(git log -1 --format=%s "$BARU")"
# Perubahan hanya dokumen/tes (.md, docs/, tests/, .github/): cukup tarik, bot tidak perlu di-build ulang/restart.
DOK=1
for f in $(git diff --name-only "$LAMA" "$BARU"); do
  case "$f" in
    *.md|docs/*|tests/*|.github/*|LICENSE|.gitignore) ;;
    *) DOK=0 ;;
  esac
done
git merge -q --ff-only "$BARU" || { log "GAGAL: git merge --ff-only"; exit 1; }
if [ "$DOK" = 1 ]; then
  log "SELESAI: ${BARU:0:7} hanya dokumen/tes, bot tidak di-restart"
  exit 0
fi

# Build dulu; container lama tetap jalan sampai build berhasil.
if ! docker compose build -q; then
  log "GAGAL build, kembali ke ${LAMA:0:7} (bot tetap memakai versi lama)"
  git reset -q --hard "$LAMA"
  echo "$BARU" > "$GAGAL"
  exit 1
fi
if ! docker compose up -d; then
  log "GAGAL start, kembali ke ${LAMA:0:7}"
  git reset -q --hard "$LAMA"
  echo "$BARU" > "$GAGAL"
  docker compose build -q && docker compose up -d
  exit 1
fi
log "SELESAI: bot berjalan dengan ${BARU:0:7}"
