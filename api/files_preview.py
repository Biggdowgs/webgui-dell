from pathlib import Path
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse

router = APIRouter()

VAULT_ROOT = Path("/srv/files").resolve()
MAX_BYTES = 2_000_000  # 2 MB


def _safe_resolve(rel_path: str) -> Path:
    rel_path = (rel_path or "").lstrip("/")
    target = (VAULT_ROOT / rel_path).resolve()

    # Block traversal / symlink escapes
    if not str(target).startswith(str(VAULT_ROOT) + "/"):
        raise HTTPException(status_code=400, detail="Invalid path")

    return target


@router.get("/api/files/preview")
def files_preview(path: str = Query(..., min_length=1)):
    target = _safe_resolve(path)

    if not target.exists():
        raise HTTPException(status_code=404, detail="Not found")
    if not target.is_file():
        raise HTTPException(status_code=400, detail="Not a file")

    size = target.stat().st_size
    if size > MAX_BYTES:
        raise HTTPException(status_code=413, detail=f"Too large to preview ({size} bytes)")

    data = target.read_bytes()

    # basic binary detection
    if b"\x00" in data[:4096]:
        raise HTTPException(status_code=415, detail="Binary file not previewable")

    text = data.decode("utf-8", errors="replace")
    return JSONResponse({"path": path, "size": size, "text": text})

from pydantic import BaseModel
import os

class MoveReq(BaseModel):
    src: str          # e.g. "test.txt" or "documents/foo.txt"
    dest_dir: str     # e.g. "downloads" / "share" / "documents" / "" for root
    new_name: str | None = None

@router.post("/api/files/move")
def move_file(req: MoveReq):
    src = _safe_resolve(req.src)

    if not src.exists() or not src.is_file():
        raise HTTPException(status_code=404, detail="Source not found")

    dest_dir = (req.dest_dir or "").strip().strip("/")
    dest_folder = _safe_resolve(dest_dir) if dest_dir else VAULT_ROOT

    if not dest_folder.exists() or not dest_folder.is_dir():
        raise HTTPException(status_code=400, detail="Destination folder not found")

    name = (req.new_name or src.name).strip()
    if not name or "/" in name or "\x00" in name:
        raise HTTPException(status_code=400, detail="Invalid filename")

    dest = (dest_folder / name).resolve()
    if not str(dest).startswith(str(VAULT_ROOT) + "/"):
        raise HTTPException(status_code=400, detail="Invalid destination")

    if dest.exists():
        raise HTTPException(status_code=409, detail="Destination already exists")

    os.replace(str(src), str(dest))
    return {"ok": True, "from": req.src, "to": str(dest.relative_to(VAULT_ROOT))}
# ---------------------------
# Delete + Rename endpoints
# ---------------------------
from pydantic import BaseModel

class DeleteReq(BaseModel):
    path: str

class RenameReq(BaseModel):
    src: str
    new_name: str

def _safe_rel_path(p: str) -> str:
    # Normalize to a safe relative path under /srv/files
    p = (p or "").strip().lstrip("/")
    if not p or p == ".":
        raise HTTPException(status_code=400, detail="Path required")
    # Block traversal
    if ".." in Path(p).parts:
        raise HTTPException(status_code=400, detail="Invalid path")
    return p

def _safe_name(n: str) -> str:
    n = (n or "").strip()
    if not n:
        raise HTTPException(status_code=400, detail="New name required")
    if "/" in n or "\\" in n:
        raise HTTPException(status_code=400, detail="New name must not contain slashes")
    if n in (".", ".."):
        raise HTTPException(status_code=400, detail="Invalid new name")
    return n

@router.post("/files/delete")
def delete_file(req: DeleteReq):
    rel = _safe_rel_path(req.path)
    target = (FILES_ROOT / rel).resolve()

    # Ensure still under root after resolve
    if FILES_ROOT not in target.parents and target != FILES_ROOT:
        raise HTTPException(status_code=400, detail="Invalid path")

    if not target.exists():
        raise HTTPException(status_code=404, detail="Not found")

    if target.is_dir():
        raise HTTPException(status_code=400, detail="Refusing to delete a directory")

    target.unlink()
    return {"ok": True, "deleted": rel}

@router.post("/files/rename")
def rename_file(req: RenameReq):
    src_rel = _safe_rel_path(req.src)
    new_name = _safe_name(req.new_name)

    src = (FILES_ROOT / src_rel).resolve()
    if FILES_ROOT not in src.parents and src != FILES_ROOT:
        raise HTTPException(status_code=400, detail="Invalid src")

    if not src.exists():
        raise HTTPException(status_code=404, detail="Source not found")

    if src.is_dir():
        raise HTTPException(status_code=400, detail="Refusing to rename a directory")

    dest = (src.parent / new_name).resolve()
    if FILES_ROOT not in dest.parents and dest != FILES_ROOT:
        raise HTTPException(status_code=400, detail="Invalid destination")

    if dest.exists():
        raise HTTPException(status_code=409, detail="Destination already exists")

    src.rename(dest)

    # Return path relative to FILES_ROOT
    new_rel = str(dest.relative_to(FILES_ROOT))
    return {"ok": True, "from": src_rel, "to": new_rel}
