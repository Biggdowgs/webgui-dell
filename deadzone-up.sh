cat > ~/fedora-webgui/deadzone-up.sh <<'SH'
#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

# (Optional) create network for later, harmless if it already exists
podman network create deadzone-net >/dev/null 2>&1 || true

echo "[+] Stopping old containers (if any)"
podman rm -f fedora-server webgui-api >/dev/null 2>&1 || true

echo "[+] Starting API"
podman run -d --name webgui-api \
  -p 9000:9000 \
  -v "$HOME/fedora-webgui/files:/srv/files:z" \
  localhost/webgui-api:latest

echo "[+] Starting nginx/ssh server"
podman run -d --name fedora-server \
  -p 2222:22 \
  -p 8081:80 \
  -v "$HOME/fedora-webgui/nginx-html:/usr/share/nginx/html:Z" \
  -v "$HOME/fedora-webgui/nginx-default.d:/etc/nginx/default.d:Z" \
  -v "$HOME/fedora-webgui/auth:/etc/nginx/auth:Z" \
  -v "$HOME/fedora-webgui/files:/srv/files:z" \
  localhost/fedora-server-ssh-nginx:latest

echo "[+] Health checks"
curl -s -o /dev/null -w "API /status => %{http_code}\n" http://127.0.0.1:9000/api/status || true
curl -s -u user:kali -o /dev/null -w "NGINX /files/list => %{http_code}\n" http://127.0.0.1:8081/files/list/ || true
curl -s -u user:kali -o /dev/null -w "NGINX /files/api/ping => %{http_code}\n" http://127.0.0.1:8081/files/api/ping || true

echo "[✓] Up"
SH

chmod +x ~/fedora-webgui/deadzone-up.sh
