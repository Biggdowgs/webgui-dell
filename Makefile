.PHONY: up down restart status logs shell nginx-reload

up:
	./scripts/bootstrap.sh

down:
	podman rm -f fedora-server webgui-api || true

restart:
	podman restart fedora-server webgui-api

status:
	podman ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"

logs:
	podman logs -n 200 fedora-server || true

shell:
	podman exec -it fedora-server bash

nginx-reload:
	podman exec -it fedora-server nginx -t
	podman exec -it fedora-server nginx -s reload
