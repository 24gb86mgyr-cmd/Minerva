"""Immutable, verified snapshots of ATHENA study ledgers."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
import time
import zipfile

MAX_BYTES = 512 * 1024 * 1024
HEX = re.compile(r"^[0-9a-f]{64}$")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def body_digest(data):
    # Match athena_resume.py's UTF-8-sig, universal-newline and Gutenberg handling.
    raw = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    def marker(which):
        return re.search(r"^\*\*\* " + which + r" OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*\s*$", raw, re.M | re.I)
    start, end = marker("START"), marker("END")
    body = raw[start.end() if start else 0:end.start() if end else len(raw)].strip()
    return sha(body.encode())


def stable_read(path, attempts=6):
    """Read a consistent file, retrying concurrent appends and replacements."""
    path = Path(path)
    if path.is_symlink():
        raise ValueError(f"Refusing symlink: {path}")
    for _ in range(attempts):
        with path.open("rb") as f:
            before = os.fstat(f.fileno())
            if before.st_size > MAX_BYTES:
                raise ValueError(f"File exceeds {MAX_BYTES} bytes: {path}")
            data = f.read(MAX_BYTES + 1)
            after = os.fstat(f.fileno())
        current = path.stat()
        key = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)
        if key(before) == key(after) == key(current) and len(data) == before.st_size:
            return data
        time.sleep(0.05)
    raise ValueError(f"File is changing; retry later: {path}")


def inspect_ledger(data):
    rows = []
    sections = set()
    digest = None
    total = None
    for number, line in enumerate(data.splitlines(), 1):
        if not line.strip():
            raise ValueError(f"Blank ledger line {number}")
        try:
            row = json.loads(line)
            section, count, source_hash = row["section"], row["total"], row["source_sha256"]
            if type(section) is not int or type(count) is not int or not 1 <= section <= count:
                raise ValueError("invalid section or total")
            if not isinstance(source_hash, str) or not HEX.fullmatch(source_hash):
                raise ValueError("invalid source hash")
            if not isinstance(row.get("reflection"), str) or not row["reflection"].strip():
                raise ValueError("missing reflection")
            if not isinstance(row.get("passage"), str):
                raise ValueError("missing passage")
            if digest is not None and (source_hash != digest or count != total):
                raise ValueError("mixed source hashes or totals")
        except (KeyError, TypeError, ValueError, UnicodeError) as exc:
            raise ValueError(f"Invalid ledger line {number}: {exc}") from exc
        digest, total = source_hash, count
        sections.add(section)
        rows.append(row)
    if not rows:
        raise ValueError("Empty ledger")
    return {"source_sha256": digest, "total": total, "records": len(rows),
            "unique_sections": len(sections), "duplicate_records": len(rows) - len(sections)}, rows


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def install_new(path, data):
    """Atomically create a private file without replacing an existing file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(prefix=".minerva-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.link(tmp, path)
        sync_dir(path.parent)
    finally:
        os.unlink(tmp)


def make_archive(ledger, texts_root=None):
    data = stable_read(ledger)
    info, rows = inspect_ledger(data)
    files = {"ledger.jsonl": data}
    source_name = None
    warning = None
    if texts_root is not None:
        name = Path(str(rows[-1].get("source", ""))).name
        root = Path(texts_root).resolve()
        candidate = root / name
        if not name or not candidate.is_file() or candidate.is_symlink() or candidate.resolve().parent != root:
            warning = "Source text unavailable in texts root"
        else:
            original = stable_read(candidate)
            if body_digest(original) != info["source_sha256"]:
                warning = "Source text digest differs; source not included"
            else:
                files["source.txt"] = original
                source_name = name
    manifest = {"format": 1, **info, "source_name": source_name,
                "files": {name: {"sha256": sha(data), "bytes": len(data)}
                          for name, data in files.items()}}
    if warning:
        manifest["warning"] = warning
    files["manifest.json"] = json.dumps(manifest, sort_keys=True, indent=2).encode()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, content in sorted(files.items()):
            # Stable metadata makes identical checkpoints deduplicate.
            entry = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o600 << 16
            z.writestr(entry, content)
    blob = out.getvalue()
    verify(blob)
    return blob, manifest


def verify(blob):
    if len(blob) > MAX_BYTES:
        raise ValueError("Archive too large")
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            entries = z.infolist()
            names = [e.filename for e in entries]
            if len(names) != len(set(names)) or set(names) not in (
                {"manifest.json", "ledger.jsonl"}, {"manifest.json", "ledger.jsonl", "source.txt"}
            ):
                raise ValueError("Unexpected or duplicate archive entries")
            if sum(e.file_size for e in entries) > MAX_BYTES:
                raise ValueError("Expanded archive too large")
            manifest = json.loads(z.read("manifest.json"))
            if manifest.get("format") != 1:
                raise ValueError("Unsupported archive format")
            expected = set(names) - {"manifest.json"}
            if set(manifest["files"]) != expected:
                raise ValueError("Manifest file list mismatch")
            for name in expected:
                content = z.read(name)
                if manifest["files"][name] != {"sha256": sha(content), "bytes": len(content)}:
                    raise ValueError(f"Checksum mismatch: {name}")
            info, _ = inspect_ledger(z.read("ledger.jsonl"))
            if any(manifest.get(k) != v for k, v in info.items()):
                raise ValueError("Ledger summary mismatch")
            if "source.txt" in expected and body_digest(z.read("source.txt")) != info["source_sha256"]:
                raise ValueError("Source digest mismatch")
            return manifest
    except (zipfile.BadZipFile, KeyError, TypeError, UnicodeError) as exc:
        raise ValueError(f"Invalid archive: {exc}") from exc


def restore(blob, destination):
    manifest = verify(blob)
    dest = Path(destination)
    # Never overwrite a live study directory.
    dest.mkdir(mode=0o700, parents=False, exist_ok=False)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for name in manifest["files"]:
            install_new(dest / name, z.read(name))
    install_new(dest / "manifest.json", json.dumps(manifest, indent=2).encode())
    return manifest
