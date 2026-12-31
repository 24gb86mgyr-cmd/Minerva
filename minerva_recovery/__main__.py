import argparse
import json
import os
from pathlib import Path
import sys
import time
from .backup import make_archive, restore, stable_read, verify
from .crypto import unseal, save_encrypted


def main():
    p = argparse.ArgumentParser(description="Preserve and verify ATHENA study checkpoints")
    sub = p.add_subparsers(dest="command", required=True)
    snap = sub.add_parser("snapshot", help="Snapshot one ledger")
    snap.add_argument("ledger", type=Path)
    snap.add_argument("--identity", type=Path, required=True)
    snap.add_argument("--store", type=Path, required=True)
    snap.add_argument("--texts-root", type=Path)
    for command in ("backup-all", "watch"):
        q = sub.add_parser(command, help="Snapshot all study ledgers" if command == "backup-all" else "Repeat snapshots until interrupted")
        q.add_argument("--study-root", type=Path, default=Path.home() / "ALEXANDRIA/study")
        q.add_argument("--store", type=Path, required=True)
        q.add_argument("--texts-root", type=Path)
        q.add_argument("--identity", type=Path, required=True)
        q.add_argument("--mirror-dir", type=Path, help="Second destination, preferably on another physical drive")
        if command == "watch":
            q.add_argument("--interval", type=int, default=300)
    q = sub.add_parser("verify", help="Verify an archive")
    q.add_argument("archive", type=Path)
    q.add_argument("--identity", type=Path, required=True)
    q = sub.add_parser("restore", help="Restore to a new directory")
    q.add_argument("archive", type=Path)
    q.add_argument("--to", type=Path, required=True)
    q.add_argument("--identity", type=Path, required=True)
    a = p.parse_args()

    if a.command == "verify":
        print(json.dumps(verify(unseal(stable_read(a.archive), a.identity)), indent=2))
        return 0
    if a.command == "restore":
        print(json.dumps(restore(unseal(stable_read(a.archive), a.identity), a.to), indent=2))
        return 0

    def run():
        ledgers = [a.ledger] if a.command == "snapshot" else sorted(a.study_root.glob("*/ledger.jsonl"))
        if not ledgers:
            raise ValueError("No ledgers found; check --study-root")
        failed = False
        for ledger in ledgers:
            try:
                blob, manifest = make_archive(ledger, a.texts_root)
                path = save_encrypted(blob, a.store, a.identity)
                if getattr(a, "mirror_dir", None):
                    mirror = a.mirror_dir.resolve()
                    if not mirror.is_dir() or mirror == a.store.resolve():
                        raise ValueError("Mirror must be an existing, distinct directory")
                    if sys.platform == "darwin" and len(mirror.parts) >= 3 and mirror.parts[1] == "Volumes":
                        if not os.path.ismount(Path(*mirror.parts[:3])):
                            raise ValueError("Mirror volume is not mounted")
                    save_encrypted(blob, mirror, a.identity)
                print(f"{path}  {manifest['unique_sections']}/{manifest['total']} sections", flush=True)
                if manifest.get("warning"):
                    print(f"Warning: {manifest['warning']} ({ledger})", file=sys.stderr, flush=True)
            except (OSError, ValueError, RuntimeError) as exc:
                print(f"ERROR {ledger}: {exc}", file=sys.stderr, flush=True)
                failed = True
        return int(failed)

    if a.command == "watch":
        if a.interval < 10:
            p.error("--interval must be at least 10 seconds")
        try:
            while True:
                try:
                    run()
                except (OSError, ValueError, RuntimeError) as exc:
                    print(f"ERROR: {exc}", file=sys.stderr, flush=True)
                time.sleep(a.interval)
        except KeyboardInterrupt:
            return 0
    return run()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
