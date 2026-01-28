#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${PROJECT_DIR:-$HOME/fedora-webgui}"
HTML_DIR="$PROJECT_DIR/nginx-html"
CONF_DIR="$PROJECT_DIR/nginx-default.d"
AUTH_DIR="$PROJECT_DIR/auth"
FILES_DIR="$PROJECT_DIR/files"
API_DIR="$PROJECT_DIR/api"

echo "[*] Ensuring directories exist..."
mkdir -p "$HTML_DIR" "$CONF_DIR" "$AUTH_DIR" "$FILES_DIR" "$API_DIR"

echo "[*] SELinux labels for container mounts..."
if command -v getenforce >/dev/null 2>&1 && [ "$(getenforce)" != "Disabled" ]; then
  sudo chcon -R -t container_file_t "$PROJECT_DIR/files" || true
fi

echo "[*] Build API image..."
podman build -t webgui-api "$API_DIR"

echo "[*] Run API container..."
podman rm -f webgui-api >/dev/null 2>&1 || true
podman run -d --replace --name webgui-api \
  -p 9000:9000 \
  localhost/webgui-api:latest

echo "[*] Run Nginx+SSHD container..."
podman rm -f fedora-server >/dev/null 2>&1 || true
podman run -d --name fedora-server \
  -p 8081:80 -p 2222:22 \
  -v "$HTML_DIR:/usr/share/nginx/html:Z" \
  -v "$CONF_DIR:/etc/nginx/default.d:Z" \
  -v "$AUTH_DIR:/etc/nginx/auth:Z" \
  -v "$FILES_DIR:/srv/files:Z" \
  fedora-server-ssh-nginx \
  bash -lc 'nginx && exec /usr/sbin/sshd -D -e'

echo
echo "[+] Done."
echo "    Admin:  http://127.0.0.1:8081/admin/"
echo "    Files:  http://127.0.0.1:8081/files/"
echo "    SSH:    ssh root@localhost -p 2222"
