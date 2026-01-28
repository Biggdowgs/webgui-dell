from pathlib import Path
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
import os
from files_preview import router as files_router
app.include_router(files_router)

router = APIRouter()

VAULT_ROOT = Path("/srv/files").resolve()

def _safe_resolve(rel_path: str) -> Path:
    rel_path = (rel_path or "").lstrip("/")
    target = (VAULT_ROOT / rel_path).resolve()
    if not str(target).startswith(str(VAULT_ROOT) + "/"):
        raise HTTPException(status_code=400, detail="Invalid path")
    return target

class MoveReq(BaseModel):
    src: str          # e.g. "downloads/foo.txt"
    dest_dir: str     # e.g. "documents" or "" for root
    new_name: str | None = None  # optional rename while moving

@router.post("/api/files/move")
def move_file(req: MoveReq):
    src = _safe_resolve(req.src)

    if not src.exists() or not src.is_file():
        raise HTTPException(status_code=404, detail="Source not found")

    # Normalize destination folder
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

    # atomic rename on same filesystem
    os.replace(str(src), str(dest))
    return {"ok": True, "from": req.src, "to": str(dest.relative_to(VAULT_ROOT))}
