# Full study recovery

The original `minerva.py` checkpoint records metadata and fingerprints. It cannot reconstruct a lost reflection. The separate `minerva_recovery` tool preserves the exact ledger, and optionally the matching source text, in an age-encrypted archive. It never pushes to GitHub.

## First backup on macOS

Install age if it is not installed. Keep the identity outside the repository and make an offline recovery copy of it. Losing the identity makes the backups unreadable. If you already created the identity for Minerva, reuse it.

```sh
brew install age
mkdir -p "$HOME/.config/minerva"
chmod 700 "$HOME/.config/minerva"
umask 077
test -e "$HOME/.config/minerva/identity.txt" || age-keygen -o "$HOME/.config/minerva/identity.txt"
chmod 600 "$HOME/.config/minerva/identity.txt"
cd "$HOME/Minerva"
python3 -m unittest discover -s recovery_tests -v
python3 -m minerva_recovery backup-all --identity "$HOME/.config/minerva/identity.txt" --store "$HOME/Minerva-backups" --texts-root "$HOME/ALEXANDRIA/texts"
```

The default study root is `~/ALEXANDRIA/study`. Use `--study-root PATH` if yours differs. Source lookup uses the ledger's source basename under `--texts-root`. Missing or mismatched sources produce a warning and the ledger is still backed up. Without `--texts-root`, only the ledger is saved.

Every checkpoint is verified by decrypting it locally before it is saved. Identical ledger snapshots are deduplicated. No original ledger is edited. A malformed or changing ledger is reported and skipped; keep the original for investigation. The archive includes full reflections and may contain the source text, so keep it private.

## Second copy

A same-disk backup cannot survive disk loss. Connect an external drive and create a folder on it, then substitute its actual mounted path

```sh
python3 -m minerva_recovery backup-all --identity "$HOME/.config/minerva/identity.txt" --store "$HOME/Minerva-backups" --texts-root "$HOME/ALEXANDRIA/texts" --mirror-dir "/Volumes/YOUR_DRIVE/Minerva-backups"
```

The mirror must already exist. On macOS an unmounted volume is rejected. Keep an offline copy and a separate offline copy of the age identity. Encrypted archives can also be copied to a private, independently managed cloud location. No cloud resources are provisioned by this tool.

## Automatic backups

After the first successful backup, install a per-user LaunchAgent

```sh
python3 scripts/install-macos-agent.py --identity "$HOME/.config/minerva/identity.txt" --store "$HOME/Minerva-backups"
```

It runs every five minutes while logged in and starts at login. Add `--mirror-dir "/Volumes/YOUR_DRIVE/Minerva-backups"` to the installer if desired. An unavailable mirror is reported and retried on the next cycle. Logs are in `~/Library/Logs/Minerva/`. The checkout and Python interpreter must remain in place. The installer refuses to overwrite an existing agent.

To stop it

```sh
launchctl bootout "gui/$(id -u)" "$HOME/Library/LaunchAgents/local.minerva.study-backup.plist"
```

The plist remains for inspection. Remove it explicitly if uninstalling. Alternatively run `python3 -m minerva_recovery watch` with the same required arguments in a terminal.

## Verify and restore

Use an actual archive filename printed by the backup command

```sh
python3 -m minerva_recovery verify "$HOME/Minerva-backups/CHECKPOINT.zip.age" --identity "$HOME/.config/minerva/identity.txt"
python3 -m minerva_recovery restore "$HOME/Minerva-backups/CHECKPOINT.zip.age" --identity "$HOME/.config/minerva/identity.txt" --to "$HOME/Minerva-recovered"
```

The destination must be new. Restore writes a ledger, manifest and, if captured, source text. Inspect the restored files before using them. Stop the study runner and preserve any existing ledger before manually restoring to `~/ALEXANDRIA/study/<first 16 characters of source_sha256>/ledger.jsonl`. Restore the matching source text as well. No automatic merge or overwrite is performed.

This tool protects committed ledger entries. An in-flight model response is protected after the study runner writes it to the ledger and Minerva takes a snapshot. Back up ATHENA scripts, model configuration and other files separately, for example with Time Machine.

Run tests with `python3 -m unittest discover -s recovery_tests -v`. Encryption unit tests use a simulated age process; test a real restore on your Mac before relying on the backup.
