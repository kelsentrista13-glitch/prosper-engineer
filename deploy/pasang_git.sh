#!/usr/bin/env bash
# Sekali saja: jadikan /opt/prosper-engineer checkout Git dari GitHub + pasang update otomatis (cron tiap 2 menit).
# Setelah ini, setiap PR yang di-Merge ke main otomatis terpasang di server dalam ~2-3 menit (tanpa zip/scp).
# .env, output/, riwayat/ dan ttd-*.png tidak ada di Git, jadi tetap aman di server.
# Jalankan:  sudo bash /opt/prosper-engineer/deploy/pasang_git.sh
set -euo pipefail
DIR=${ENGINEER_DIR:-/opt/prosper-engineer}
REPO=git@github-engineer:kelsentrista13-glitch/prosper-engineer.git
KEY=/root/.ssh/github_engineer

mkdir -p /root/.ssh && chmod 700 /root/.ssh
[ -f "$KEY" ] || ssh-keygen -q -t ed25519 -f "$KEY" -N "" -C "server-prosper-engineer-$(date +%Y%m%d)"
# Alias host sendiri: deploy key GitHub hanya berlaku untuk satu repo, kunci bot voucher tidak bisa dipakai.
grep -q "Host github-engineer" /root/.ssh/config 2>/dev/null || cat >> /root/.ssh/config <<EOF

Host github-engineer
  HostName github.com
  User git
  IdentityFile $KEY
  IdentitiesOnly yes
  StrictHostKeyChecking accept-new
EOF
grep -q '^github.com ' /root/.ssh/known_hosts 2>/dev/null || ssh-keyscan -t ed25519,rsa,ecdsa github.com >> /root/.ssh/known_hosts 2>/dev/null || true
until { ssh -T -o BatchMode=yes git@github-engineer 2>&1 || true; } | grep -q "successfully authenticated"; do
  echo
  echo "Tambahkan deploy key ini di GitHub (JANGAN centang Allow write access):"
  echo "  https://github.com/kelsentrista13-glitch/prosper-engineer/settings/keys/new"
  echo "  Judul: Server Prosper Engineer"
  echo
  cat "$KEY.pub"
  echo
  echo "Menunggu key ditambahkan (cek tiap 15 detik)..."
  sleep 15
done
echo "Deploy key OK."

cd "$DIR"
git config --global --add safe.directory "$DIR"
if [ ! -d .git ]; then
  git init -q
  git remote add origin "$REPO"
fi
git remote set-url origin "$REPO"
git fetch -q origin main
# Samakan file kode dengan GitHub main. File yang di-.gitignore (.env, output/, riwayat/, ttd) tidak disentuh.
git checkout -q -B main origin/main -f
git branch -q --set-upstream-to=origin/main main
echo "Kode server = GitHub main $(git rev-parse --short HEAD): $(git log -1 --format=%s)"

NET=$(docker network ls --format '{{.Name}}' | grep -m1 '^prosper-voucher' || true)
if [ -n "$NET" ] && ! grep -q '^VOUCHER_NET=' .env; then echo "VOUCHER_NET=$NET" >> .env; fi
docker compose up -d --build

chmod +x deploy/update_otomatis.sh
cat > /etc/cron.d/prosper-engineer <<EOF
# Update otomatis bot engineer dari GitHub main (setelah PR di-Merge)
*/2 * * * * root $DIR/deploy/update_otomatis.sh >> /var/log/prosper-engineer-update.log 2>&1
EOF
chmod 644 /etc/cron.d/prosper-engineer
echo
echo "SELESAI. Update otomatis aktif: Merge PR di GitHub = terpasang di server dalam ~2-3 menit."
echo "Log update: sudo tail /var/log/prosper-engineer-update.log"
