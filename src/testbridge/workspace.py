"""Export the current contents of tracked regular files into a disposable snapshot."""

import hashlib
import os
import stat
import subprocess
from pathlib import Path

MAX_FILES = 2000
MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_TOTAL_BYTES = 32 * 1024 * 1024
PRIVATE_PARTS = {".git", ".codex", ".ssh", ".aws", ".venv", "node_modules", "plans", ".testbridge"}
PRIVATE_NAMES = {"auth.json", "credentials.json", "secrets.json", "secrets.toml"}


def export_snapshot(project: Path, destination: Path) -> str:
    root = project.resolve(strict=True)
    tracked = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        check=True,
        capture_output=True,
        timeout=10,
    ).stdout
    names = sorted(set(os.fsdecode(name) for name in tracked.split(b"\0") if name))
    if len(names) > MAX_FILES:
        raise ValueError("Project exceeds the snapshot file limit.")
    digest = hashlib.sha256()
    total = 0
    destination.mkdir(mode=0o755)
    for name in names:
        relative = Path(name)
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or set(relative.parts) & PRIVATE_PARTS
            or relative.name.lower() in PRIVATE_NAMES
            or relative.name.lower().startswith(".env")
            or relative.suffix.lower() in {".pem", ".key", ".p12", ".pfx"}
        ):
            continue
        source = root / relative
        if source.resolve() != source or not source.is_file():
            raise ValueError(
                f"Tracked path is missing or is not a regular, non-symlink file: {name}"
            )
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise ValueError(f"Not a regular file: {name}")
            raw = stream.read(MAX_FILE_BYTES + 1)
            after = os.fstat(stream.fileno())
        if (
            len(raw) > MAX_FILE_BYTES
            or before.st_size != len(raw)
            or before.st_mtime_ns != after.st_mtime_ns
            or before.st_ctime_ns != after.st_ctime_ns
        ):
            raise ValueError(f"File changed or exceeded snapshot limit: {name}")
        total += len(raw)
        if total > MAX_TOTAL_BYTES:
            raise ValueError("Project exceeds the snapshot byte limit.")
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        target.chmod(0o644)
        digest.update(os.fsencode(name) + b"\0" + hashlib.sha256(raw).digest())
    return "sha256:" + digest.hexdigest()
