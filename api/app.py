
from fastapi import FastAPI
from fastapi import UploadFile, File, Form, HTTPException
from fastapi.responses import JSONResponse
import os, time, shutil
from pathlib import Path
import subprocess
from files_preview import router as files_router


app = FastAPI()
app.include_router(files_router)


BOOT_TIME = time.time()

def read_first_line(path: str) -> str:
    with open(path, "r") as f:
        return f.readline().strip()

def read_file(path: str) -> str:
    with open(path, "r") as f:
        return f.read()

def fmt_bytes(n: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    x = float(n)
    for u in units:
        if x < 1024 or u == units[-1]:
            return f"{x:.1f} {u}"
        x /= 1024
    return f"{x:.1f} TB"

def uptime_str(seconds: int) -> str:
    d, rem = divmod(seconds, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    if d:
        return f"{d}d {h:02}h {m:02}m"
    return f"{h:02}h {m:02}m {s:02}s"

def mem_info():
    # /proc/meminfo values are in kB
    info = {}
    for line in read_file("/proc/meminfo").splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            info[k.strip()] = v.strip()
    total_kb = int(info["MemTotal"].split()[0])
    avail_kb = int(info.get("MemAvailable", "0 kB").split()[0])
    used_kb = total_kb - avail_kb
    return {
        "total": total_kb * 1024,
        "used": used_kb * 1024,
        "available": avail_kb * 1024,
        "used_pct": round((used_kb / total_kb) * 100, 1) if total_kb else 0.0
    }

def disk_info(path="/"):
    du = shutil.disk_usage(path)
    used_pct = (du.used / du.total * 100) if du.total else 0.0
    return {
        "path": path,
        "total": du.total,
        "used": du.used,
        "free": du.free,
        "used_pct": round(used_pct, 1)
    }

def load_info():
    return read_first_line("/proc/loadavg").split()[:3]

def cpu_times():
    # First line: cpu  user nice system idle iowait irq softirq steal guest guest_nice
    parts = read_first_line("/proc/stat").split()
    vals = list(map(int, parts[1:]))  # skip 'cpu'
    total = sum(vals)
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)  # idle + iowait
    return total, idle

_last_cpu = {"t": None, "i": None, "ts": None}

def cpu_usage_pct():
    global _last_cpu
    t2, i2 = cpu_times()
    now = time.time()

    if _last_cpu["t"] is None:
        _last_cpu = {"t": t2, "i": i2, "ts": now}
        return 0.0  # first sample

    t1, i1 = _last_cpu["t"], _last_cpu["i"]
    dt = t2 - t1
    di = i2 - i1
    _last_cpu = {"t": t2, "i": i2, "ts": now}

    if dt <= 0:
        return 0.0
    used = (dt - di) / dt * 100
    return round(used, 1)

def net_info():
    # /proc/net/dev: interface: bytes ... bytes ...
    lines = read_file("/proc/net/dev").splitlines()
    data = []
    for line in lines[2:]:
        if ":" not in line:
            continue
        iface, rest = line.split(":", 1)
        iface = iface.strip()
        cols = rest.split()
        rx_bytes = int(cols[0])
        tx_bytes = int(cols[8])
        data.append({"iface": iface, "rx_bytes": rx_bytes, "tx_bytes": tx_bytes})
    # Sort so physical-ish interfaces show first
    data.sort(key=lambda x: (x["iface"].startswith("lo"), x["iface"]))
    return data

@app.get("/api/ping")
def ping():
    return {"pong": True, "ts": int(time.time())}

@app.get("/api/status")
def status():
    # Uptime: prefer /proc/uptime if available
    try:
        up = float(read_first_line("/proc/uptime").split()[0])
    except Exception:
        up = time.time() - BOOT_TIME

    cpu_pct = cpu_usage_pct()
    mem = mem_info()
    disk = disk_info("/")
    load = load_info()
    nets = net_info()

    return JSONResponse({
        "container": os.uname().nodename,
        "uptime_seconds": int(up),
        "uptime": uptime_str(int(up)),
        "load": " ".join(load),
        "cpu_used_pct": cpu_pct,
        "memory": mem,
        "disk": disk,
        "network": nets,
        "nginx": "reverse-proxied"
    })

FILES_ROOT = Path("/srv/files")

def vault_stats():
    if not FILES_ROOT.exists():
        return {"enabled": False, "reason": "files mount missing", "path": str(FILES_ROOT)}

    total_size = 0
    count = 0
    newest = None  # (mtime, path, size)

    for p in FILES_ROOT.rglob("*"):
        if p.is_file():
            try:
                st = p.stat()
            except Exception:
                continue
            count += 1
            total_size += st.st_size
            item = (st.st_mtime, str(p.relative_to(FILES_ROOT)), st.st_size)
            if newest is None or item[0] > newest[0]:
                newest = item

    out = {
        "enabled": True,
        "path": str(FILES_ROOT),
        "file_count": count,
        "total_bytes": total_size,
    }
    if newest:
        out["newest"] = {"path": newest[1], "bytes": newest[2], "mtime": int(newest[0])}
    else:
        out["newest"] = None
    return out

@app.get("/api/vault")
def api_vault():
    return vault_stats()

@app.get("/api/logs")
def api_logs(name: str = "nginx", lines: int = 200):
    # Read-only logs via journalctl isn't available in most minimal containers.
    # We’ll support nginx access/error logs if present.
    lines = max(10, min(lines, 2000))

    if name == "nginx":
        candidates = ["/var/log/nginx/error.log", "/var/log/nginx/access.log"]
    else:
        return JSONResponse({"error": "only nginx logs supported here"}, status_code=400)

    results = {}
    for path in candidates:
        try:
            # tail inside container filesystem
            proc = subprocess.run(["tail", "-n", str(lines), path], capture_output=True, text=True)
            if proc.returncode == 0:
                results[path] = proc.stdout
        except Exception:
            pass

    if not results:
        return JSONResponse({"error": "no logs found in container"}, status_code=404)

    return {"name": name, "lines": lines, "logs": results}
FILES_ROOT = Path("/srv/files")

def safe_subpath(p: str) -> Path:
    p = (p or "").strip().lstrip("/")
    target = (FILES_ROOT / p).resolve()
    root = FILES_ROOT.resolve()
    if target != root and root not in target.parents:
        raise HTTPException(status_code=400, detail="Invalid path")
    return target

@app.post("/api/upload")
async def api_upload(file: UploadFile = File(...), path: str = Form("")):
    if not FILES_ROOT.exists():
        raise HTTPException(status_code=500, detail="files mount missing")

    dest_dir = safe_subpath(path)
    dest_dir.mkdir(parents=True, exist_ok=True)

    name = os.path.basename(file.filename or "upload.bin")
    if not name:
        raise HTTPException(status_code=400, detail="Bad filename")

    dest = (dest_dir / name).resolve()
    root = FILES_ROOT.resolve()
    if root not in dest.parents:
        raise HTTPException(status_code=400, detail="Invalid filename")

    with open(dest, "wb") as f:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            f.write(chunk)

    return {"ok": True, "saved": str(dest.relative_to(FILES_ROOT))}
