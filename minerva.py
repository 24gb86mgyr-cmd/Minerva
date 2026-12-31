#!/usr/bin/env python3
"""Compact, encrypted, metadata-only study checkpoints. Python 3.9+; age CLI."""
import argparse
import datetime as dt
import hashlib
import json
import lzma
import re
import subprocess
import sys
import uuid
from pathlib import Path

MAX_ATTACHMENT = 1024 * 1024
SAFE_TYPES = {".md", ".txt", ".json", ".jsonl", ".csv", ".py"}
ROOT = Path(__file__).resolve().parent

def sha256(data):
    return hashlib.sha256(data).hexdigest()

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")

def ranges(numbers):
    result = []
    for number in sorted(set(numbers)):
        if result and number == result[-1][1] + 1:
            result[-1][1] = number
        else:
            result.append([number, number])
    return result

def summarize(path):
    # Read the atomically replaced ledger once, never write to it.
    data = path.read_bytes()
    seen = {}
    source = None
    total = None
    duplicates = 0
    for line_number, line in enumerate(data.splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        n = row.get("section")
        t = row.get("total")
        digest = row.get("source_sha256")
        if (type(n) is not int or type(t) is not int or not 1 <= n <= t
            or not isinstance(digest, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", digest)):
            raise ValueError(f"Invalid ledger metadata at line {line_number}")
        if source is None:
            source, total = digest, t
        if (digest, t) != (source, total):
            raise ValueError("Mixed source editions or totals; use separate ledgers")
        reflection = row.get("reflection")
        passage = row.get("passage")
        if not isinstance(reflection, str) or not reflection.strip():
            raise ValueError(f"Missing reflection on line {line_number}")
        if not isinstance(passage, str) or not passage.strip():
            raise ValueError(f"Missing passage on line {line_number}")
        duplicates += n in seen
        seen[n] = {
            "section": n, "timestamp": row.get("timestamp"),
            "model": row.get("model"), "stop": row.get("done_reason"),
            "reflection_sha256": sha256(reflection.encode("utf-8")),
            "passage_sha256": sha256(passage.encode("utf-8")),
            "reflection_words": len(reflection.split()),
            "passage_words": len(passage.split()),
            "provenance": "transcript-derived" if row.get("recovery") else "ledger",
        }
    if not seen:
        raise ValueError("Empty ledger")
    return {
        "ledger_sha256": sha256(data), "source_sha256": source, "total": total,
        "recorded": len(seen), "duplicate_rows": duplicates,
        "completed_ranges": ranges(seen),
        "missing_ranges": ranges(set(range(1, total + 1)) - set(seen)),
        "length_stops": sorted(n for n, row in seen.items() if row["stop"] == "length"),
        "sections": [seen[n] for n in sorted(seen)],
    }

def timings(path):
    starts = {}
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^(\S+) (Studying section|Saved) (\d+)[/,]", line)
        if not m:
            continue
        try:
            stamp = dt.datetime.fromisoformat(m[1])
        except ValueError:
            continue
        n = int(m[3])
        if m[2] == "Studying section":
            starts[n] = stamp
        elif n in starts:
            try:
                elapsed = (stamp - starts.pop(n)).total_seconds()
            except TypeError:
                continue
            if elapsed >= 0:
                rows.append({"section": n, "elapsed_s": elapsed})
    return rows

def selected_file(path):
    if path.is_symlink() or not path.is_file() or path.suffix.lower() not in SAFE_TYPES:
        raise ValueError(f"Not an approved small text file: {path.name}")
    if path.stat().st_size > MAX_ATTACHMENT:
        raise ValueError(f"Attachment exceeds 1 MiB: {path.name}")
    data = path.read_bytes()
    if len(data) > MAX_ATTACHMENT:
        raise ValueError(f"Attachment exceeds 1 MiB: {path.name}")
    return {"name": path.name, "sha256": sha256(data), "text": data.decode("utf-8")}

def run(cmd, **kwargs):
    return subprocess.run(cmd, check=True, **kwargs)

def checkpoint(a):
    payload = {
        "schema": "minerva-checkpoint-v1",
        "captured_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "study": summarize(a.ledger),
        "timings": timings(a.log) if a.log else [],
        "selected_files": [selected_file(p) for p in a.file],
    }
    # xz/LZMA compresses the compact UTF-8 JSON before authenticated age encryption.
    # No plaintext temporary file and no plaintext git object.
    encrypted = run(["age", "-a", "-r", a.recipient],
                    input=lzma.compress(canonical(payload), preset=6),
                    stdout=subprocess.PIPE).stdout
    if not encrypted.startswith(b"-----BEGIN AGE ENCRYPTED FILE-----"):
        raise ValueError("Expected ASCII-armored age ciphertext")
    dest = ROOT / "checkpoints"
    dest.mkdir(exist_ok=True)
    if dest.is_symlink() or dest.resolve().parent != ROOT:
        raise ValueError("Unsafe checkpoint directory")
    tag = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = dest / f"{tag}-{uuid.uuid4().hex[:8]}.json.xz.age"
    with output.open("xb") as f:
        f.write(encrypted)
        f.flush()
    print(f"Encrypted checkpoint: {output}; {len(encrypted)} bytes")
    if a.push:
        remote = run(["git", "-C", str(ROOT), "remote", "get-url", "origin"],
                     stdout=subprocess.PIPE, text=True).stdout.strip()
        if remote not in ("https://github.com/24gb86mgyr-cmd/Minerva.git",
                          "https://github.com/24gb86mgyr-cmd/Minerva",
                          "git@github.com:24gb86mgyr-cmd/Minerva.git"):
            raise ValueError("Unexpected Git origin; encrypted checkpoint remains local")
        branch = run(["git", "-C", str(ROOT), "branch", "--show-current"],
                     stdout=subprocess.PIPE, text=True).stdout.strip()
        if branch != "main":
            raise ValueError("Expected main; encrypted checkpoint remains local")
        relative = str(output.relative_to(ROOT))
        run(["git", "-C", str(ROOT), "add", "--", relative])
        run(["git", "-C", str(ROOT), "commit", "--only", "-m", "Encrypted checkpoint", "--", relative])
        run(["git", "-C", str(ROOT), "push", "origin", "HEAD:main"])
        print("Remote push succeeded.")

def inspect(a):
    decrypted = run(["age", "-d", "-i", str(a.identity), str(a.checkpoint)],
                    stdout=subprocess.PIPE).stdout
    data = json.loads(lzma.decompress(decrypted))
    if data.get("schema") != "minerva-checkpoint-v1":
        raise ValueError("Unsupported checkpoint schema")
    print(json.dumps(data, ensure_ascii=False, indent=2))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("checkpoint")
    p.add_argument("--ledger", type=Path, required=True)
    p.add_argument("--log", type=Path)
    p.add_argument("--file", type=Path, action="append", default=[],
                   help="Explicitly select a small benchmark, curriculum or source-code file")
    p.add_argument("--recipient", required=True, help="Public age recipient (not private identity)")
    p.add_argument("--push", action="store_true")
    p.set_defaults(func=checkpoint)
    p = sub.add_parser("inspect")
    p.add_argument("--identity", type=Path, required=True)
    p.add_argument("checkpoint", type=Path)
    p.set_defaults(func=inspect)
    a = parser.parse_args()
    try:
        a.func(a)
    except (OSError, ValueError, TypeError, subprocess.CalledProcessError) as e:
        sys.exit(f"Minerva: {e}")

if __name__ == "__main__":
    main()
