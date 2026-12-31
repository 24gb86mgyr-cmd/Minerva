#!/usr/bin/env python3
"""Explicitly install a per-user macOS LaunchAgent for Minerva."""
import argparse
import os
from pathlib import Path
import plistlib
import subprocess
import sys

p = argparse.ArgumentParser()
p.add_argument("--store", type=Path, default=Path.home() / "Minerva-backups")
p.add_argument("--mirror-dir", type=Path)
p.add_argument("--identity", type=Path, required=True)
a = p.parse_args()
if sys.platform != "darwin":
    p.error("macOS only")
repo = Path(__file__).resolve().parents[1]
home = Path.home()
label = "local.minerva.study-backup"
plist = home / "Library/LaunchAgents" / (label + ".plist")
if plist.exists():
    p.error(f"{plist} already exists. Unload and remove it explicitly before reinstalling.")
logs = home / "Library/Logs/Minerva"
logs.mkdir(parents=True, exist_ok=True, mode=0o700)
args = [sys.executable, "-m", "minerva_recovery", "backup-all", "--identity", str(a.identity.expanduser().resolve()), "--store", str(a.store.expanduser().resolve()),
        "--texts-root", str(home / "ALEXANDRIA/texts")]
if a.mirror_dir:
    args += ["--mirror-dir", str(a.mirror_dir.expanduser().resolve())]
config = {"Label": label, "ProgramArguments": args, "WorkingDirectory": str(repo),
          "EnvironmentVariables": {"PATH": os.environ.get("PATH", "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin")},
          "RunAtLoad": True, "StartInterval": 300,
          "StandardOutPath": str(logs / "output.log"), "StandardErrorPath": str(logs / "error.log")}
plist.parent.mkdir(parents=True, exist_ok=True)
with plist.open("xb") as f:
    os.chmod(plist, 0o600)
    plistlib.dump(config, f)
result = subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist)])
if result.returncode:
    sys.exit(f"Launch failed. Configuration remains at {plist}; inspect it before retrying.")
print(f"Installed {label}. Logs: {logs}")
