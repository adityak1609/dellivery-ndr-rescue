#!/usr/bin/env bash
# Run as root on a dedicated Ubuntu 24.04 host with static IPv4 and ports 80/443.
set -euo pipefail
cd /opt/dellivery
ip="${1:?Supply the attached public IPv4 address}"
python3 -c 'import ipaddress,sys; ipaddress.IPv4Address(sys.argv[1])' "$ip"
export DEBIAN_FRONTEND=noninteractive
apt-get -o DPkg::Lock::Timeout=180 update -qq
apt-get -o DPkg::Lock::Timeout=180 install -y -qq docker.io docker-compose-v2 nginx python3-venv curl
systemctl enable --now docker nginx
umask 077
if [ ! -s .env ]; then
  python3 - <<'PY'
import base64, secrets
from pathlib import Path
settings={
 "RESCUE_SECRET":base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
 "RESCUE_DB_PASSWORD":secrets.token_urlsafe(32),
 "OPS_TOKEN":secrets.token_urlsafe(36),
 "FEED_WEBHOOK_TOKEN":secrets.token_urlsafe(36),
 "TMS_BASE_URL":"https://d2fx6o52qv8n2b.cloudfront.net",
 "ENABLE_EVAL_HOOKS":"true"
}
Path(".env").write_text("".join(f"{k}={v}\n" for k,v in settings.items()))
PY
fi
umask 022
docker compose up -d --build --wait --wait-timeout 180
mkdir -p /var/www/ndr
cat >/etc/nginx/sites-available/default <<'CONF'
server {
    listen 80 default_server;
    server_name _;
    access_log off;
    error_log /dev/null crit;
    location /.well-known/acme-challenge/ { root /var/www/ndr; }
    location / { return 404; }
}
CONF
nginx -t
systemctl reload nginx
if [ ! -x /opt/ndr-acme/bin/certbot ]; then
    python3 -m venv /opt/ndr-acme
    /opt/ndr-acme/bin/pip -q install 'certbot>=5.4,<7'
fi
/opt/ndr-acme/bin/certbot certonly --non-interactive --agree-tos --register-unsafely-without-email \
  --preferred-profile shortlived --webroot --webroot-path /var/www/ndr --ip-address "$ip" \
  --keep-until-expiring --deploy-hook 'systemctl reload nginx'
cat >/etc/nginx/conf.d/ndr.conf <<'CONF'
limit_req_zone $binary_remote_addr zone=ndr:10m rate=10r/s;
server {
    listen 443 ssl default_server;
    server_name _;
    ssl_certificate /etc/letsencrypt/live/ADDRESS/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/ADDRESS/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    access_log off;
    error_log /dev/null crit;
    client_max_body_size 16k;
    location / {
        limit_req zone=ndr burst=60 nodelay;
        limit_req_status 429;
        proxy_pass http://127.0.0.1:8790;
        proxy_read_timeout 300s;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
    }
}
CONF
sed -i "s/ADDRESS/$ip/g" /etc/nginx/conf.d/ndr.conf
nginx -t
systemctl reload nginx
cat >/etc/cron.d/dellivery <<'CRON'
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
22 */6 * * * root /opt/ndr-acme/bin/certbot renew --quiet --deploy-hook "systemctl reload nginx"
*/5 * * * * root cd /opt/dellivery && (curl -fsS --retry 3 --retry-delay 5 --max-time 10 http://127.0.0.1:8790/healthz >/dev/null || docker compose up -d --force-recreate --no-deps api $(docker compose config --services | grep -x intent || true))
17 2 * * * root cd /opt/dellivery && umask 077 && mkdir -p /var/backups/ndr && docker compose exec -T db pg_dump -U rescue -Fc rescue > /var/backups/ndr/rescue-$(date +\%u).dump
CRON
if [ -f compose.override.yaml ]; then
  cat >>/etc/cron.d/dellivery <<'CRON'
*/5 * * * * root cd /opt/dellivery && (docker compose exec -T api /app/.venv/bin/python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:18993/health', timeout=10)" || docker compose up -d --no-deps --force-recreate intent)
CRON
fi
systemctl enable --now cron
curl -fsS http://127.0.0.1:8790/healthz
