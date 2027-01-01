"""Minerva protection for the Leonardo recovery ledger and AthenaRome.py."""
import argparse
import datetime as dt
import fcntl
import io
import json
import lzma
import os
from pathlib import Path
import plistlib
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile

from minerva import canonical, summarize
from minerva_recovery.backup import install_new, make_archive, sha, stable_read
from minerva_recovery.crypto import run, save_encrypted

HOME = Path.home()
ROOT = Path(__file__).resolve().parent
KEY = HOME / ".config/minerva/identity.txt"
STORE = HOME / "Minerva-backups"
LEO = None
GIB = HOME / "ALEXANDRIA/Gibbon"
BOOK = "ATHENA-Gibbon.pyz"
EXPECTED = "ae08ad600469adecc19acd050c5d6cc194f25b6088307528c01a66479d63d893"
URL = "https://github.com/24gb86mgyr-cmd/Minerva.git"
LABEL = "local.minerva.alexandria"
DDL = "CREATE TABLE parts(vol integer,a integer,b integer,h text,m text,v blob,t integer,at text,primary key(vol,a))"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def books(raw):
    require(sha(raw) == EXPECTED, "Unexpected Gibbon edition")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        texts = []
        for item in json.loads(z.read("sources.json")):
            data = z.read(item["file"])
            require(sha(data) == item["sha256"], "Source digest mismatch")
            body = data.decode("utf-8-sig").replace("\r", "").split("*** START OF", 1)[1]
            texts.append(body.split("\n", 1)[1].split("*** END OF", 1)[0].strip())
        require(len(texts) == 6, "Expected six volumes")
        return texts


def snapshot(path):
    # A single read transaction includes committed WAL rows. Never copy a live file.
    require(path.is_file() and not path.is_symlink(), "Missing Rome/Progress.sqlite")
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "SQLite integrity error")
        rows = db.execute("SELECT vol,a,b,h,m,v,t,at FROM parts ORDER BY vol,a").fetchall()
        require(rows, "No committed Rome passages")
        return rows
    finally:
        db.close()


def encode(rows, texts, restore=False):
    # Store only positions, never the eight-word quotation, in Git metadata.
    result = []
    vol = 1
    pos = 0
    for n,a,b,h,m,value,t,at in rows:
        if pos == len(texts[vol-1]):
            vol += 1
            pos = 0
        require(n == vol and n <= len(texts) and a == pos and a < b <= len(texts[n-1]),
                "Noncontiguous Gibbon coverage")
        piece = texts[n-1][a:b]
        require(sha(piece.encode()) == h and m == rows[0][4], "Edition or model changed")
        clean = " ".join(piece.split())
        if restore:
            x,y = value
            require(0 <= x < y <= len(clean), "Invalid bookmark range")
            key = clean[x:y]
            value = key.encode()
        else:
            key = value.decode()
            x = clean.index(key)
            value = [x,x+len(key)]
        require(len(key.split()) == 8, "Invalid Gibbon bookmark")
        result.append([n,a,b,h,m,value,t,at])
        pos = b
    return result


def rebuild(meta, raw, dest):
    require(meta["format"] == "athena-rome-v1" and meta["source"] == sha(raw), "Wrong edition")
    rows = encode(meta["rows"], books(raw), True)
    require(rows, "Empty snapshot")
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    out = dest / "Progress.sqlite"
    db = sqlite3.connect(out)
    try:
        with db:
            db.execute(DDL)
            db.executemany("INSERT INTO parts VALUES(?,?,?,?,?,?,?,?)", rows)
    finally:
        db.close()
    require(snapshot(out) == list(map(tuple, rows)), "Restored rows differ")
    return rows


def seal(data):
    recipient = run(["age-keygen", "-y", str(KEY)]).decode().strip()
    encrypted = run(["age", "-a", "-r", recipient], data)
    require(encrypted.startswith(b"-----BEGIN AGE ENCRYPTED FILE-----"), "Expected age armor")
    require(open_age(encrypted) == data, "Decryption mismatch")
    return encrypted


def open_age(data):
    return run(["age", "-d", "-i", str(KEY)], data)


def private(name, data):
    path = STORE / "Rome" / (name + "-" + sha(data) + ".age")
    if not path.exists():
        install_new(path, seal(data))
    require(open_age(stable_read(path)) == data, "Private backup mismatch")
    return path


def git(cwd, *args):
    return subprocess.check_output(["git", "-C", str(cwd), *args], timeout=120)


def publish(cipher, stamp):
    # Fresh checkout avoids publishing local commits, untracked files or staged changes.
    require(cipher.startswith(b"-----BEGIN AGE ENCRYPTED FILE-----"), "Refusing plaintext")
    name = "checkpoints/" + stamp + "-" + sha(cipher)[:8] + ".json.xz.age"
    with tempfile.TemporaryDirectory() as temp:
        git(temp, "clone", "-q", "--depth=1", "--branch=main", URL, ".")
        folder = Path(temp) / "checkpoints"
        require(not folder.is_symlink(), "Unsafe checkpoint directory")
        install_new(Path(temp) / name, cipher)
        git(temp, "add", "--", name)
        git(temp, "-c", "user.name=Minerva", "-c", "user.email=minerva@users.noreply.github.com",
            "commit", "-q", "--only", "-m", "Encrypted checkpoint", "--", name)
        git(temp, "push", "origin", "HEAD:main")
        git(temp, "fetch", "-q", "origin", "main")
        require(git(temp, "show", "FETCH_HEAD:" + name) == cipher, "Remote readback failed")
        print("Verified on GitHub:", name, flush=True)


def find_ledger():
    if LEO is not None:
        return LEO / "study/77383dbf9d504775/ledger.jsonl"
    matches = list(HOME.glob("ATHENA-Resume-*/ALEXANDRIA/study/77383dbf9d504775/ledger.jsonl"))
    require(len(matches) == 1, "Expected exactly one recovered Leonardo ledger")
    return matches[0]


def backup(push, scheduled=False):
    errors = []
    study = meta = None
    try:
        ledger = find_ledger()
        leo = ledger.parents[2]
        blob, manifest = make_archive(ledger, leo / "texts")
        path = save_encrypted(blob, STORE, KEY)
        print("Verified private Leonardo:", manifest["unique_sections"], path, flush=True)
        if manifest.get("warning"):
            print(manifest["warning"])
        study = summarize(ledger)
        require(study["ledger_sha256"] == manifest["files"]["ledger.jsonl"]["sha256"],
                "Leonardo ledger changed, retry")
    except Exception as exc:
        errors.append("Leonardo: " + str(exc))
    try:
        raw = stable_read(GIB / BOOK)
        rows = snapshot(GIB / "Rome/Progress.sqlite")
        meta = dict(format="athena-rome-v1", source=sha(raw), rows=encode(rows, books(raw)))
        data = canonical(meta)
        with tempfile.TemporaryDirectory() as td:
            restored = rebuild(json.loads(data), raw, Path(td) / "Rome")
            require(list(map(tuple, restored)) == rows, "Rome restore test failed")
        path = private("progress.json", data)
        print("Verified private Rome:", len(rows), "passages,", path, flush=True)
        for item in [BOOK, "AthenaRome.py", "Rome/Report.txt", "Rome/Evidence.txt", "Rome/Report.pending"]:
            src = GIB / item
            if src.is_file():
                private(src.name, stable_read(src))
            elif item in (BOOK, "AthenaRome.py"):
                errors.append("Missing " + item)
        plan = find_ledger().parents[2] / "curriculum/extended-reading-plan.md"
        if plan.is_file():
            private(plan.name, stable_read(plan))
    except Exception as exc:
        errors.append("Gibbon: " + str(exc))
        meta = None
    if push and study and meta:
        content = dict(schema="minerva-checkpoint-v1", study=study, timings=[], selected_files=[], rome=meta)
        token = sha(canonical(content))
        marker = STORE / "last-verified-remote"
        prior = marker.read_text().strip() if marker.exists() else ""
        due = not scheduled or not prior or time.time()-marker.stat().st_mtime >= 1800
        if prior != token and (due or (GIB / "Rome/Report.txt").exists()):
            now = dt.datetime.now(dt.timezone.utc)
            content["captured_utc"] = now.isoformat()
            cipher = seal(lzma.compress(canonical(content)))
            publish(cipher, now.strftime("%Y%m%dT%H%M%SZ"))
            marker.write_text(token)
        elif prior == token:
            print("Unchanged since verified remote checkpoint")
    if errors:
        raise ValueError(" | ".join(errors))


def install(push):
    require(sys.platform == "darwin", "LaunchAgent requires macOS")
    plist = HOME / "Library/LaunchAgents" / (LABEL + ".plist")
    logs = HOME / "Library/Logs/Minerva"
    logs.mkdir(mode=0o700, parents=True, exist_ok=True)
    args = [sys.executable, str(ROOT / "preserve.py"), "--scheduled"]
    if push:
        args.append("--push")
    spec = dict(Label=LABEL, ProgramArguments=args, StartInterval=300, RunAtLoad=True,
                EnvironmentVariables={"PATH": os.environ["PATH"], "GIT_TERMINAL_PROMPT":"0"},
                StandardOutPath=str(logs / "rome.log"), StandardErrorPath=str(logs / "rome.err"))
    if not plist.exists():
        install_new(plist, plistlib.dumps(spec))
    require(plistlib.loads(plist.read_bytes()) == spec, "Existing agent differs")
    target = f"gui/{os.getuid()}"
    if subprocess.run(["launchctl", "print", target + "/" + LABEL], capture_output=True).returncode:
        subprocess.run(["launchctl", "bootstrap", target, str(plist)], check=True)
    print("Installed", LABEL, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--push", action="store_true")
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--scheduled", action="store_true")
    parser.add_argument("--restore", type=Path)
    parser.add_argument("--to", type=Path)
    parser.add_argument("--book", type=Path, default=GIB / BOOK)
    a = parser.parse_args()
    os.umask(0o077)
    os.environ["GIT_TERMINAL_PROMPT"] = "0"
    require(KEY.is_file() and not KEY.is_symlink(), "Existing Minerva identity required")
    require(not STORE.is_symlink() and not (STORE / "Rome").is_symlink()
            and not STORE.resolve().is_relative_to(ROOT), "Invalid backup store")
    STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
    if a.restore:
        require(a.to and not a.push and not a.install, "Use --restore FILE --to NEW_DIRECTORY")
        data = open_age(stable_read(a.restore))
        meta = json.loads(data) if data.startswith(b"{") else json.loads(lzma.decompress(data))["rome"]
        rows = rebuild(meta, stable_read(a.book), a.to)
        print("Restored and verified", len(rows), "passages in", a.to)
        return
    with (STORE / "rome.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if a.install:
            try:
                install(a.push)
            except Exception as exc:
                print("Scheduling failed:", exc, file=sys.stderr)
                backup(a.push)
                raise
        backup(a.push, a.scheduled)


if __name__ == "__main__":
    main()
