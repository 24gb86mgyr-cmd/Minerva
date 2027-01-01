# ALEXANDRIA recovery

From this checkout, run `python3 preserve.py --install --push` on macOS with age,
your existing ~/.config/minerva/identity.txt, and HTTPS GitHub credentials.
Omit --install for a single run. Omit --push for private local backups only.
No Ollama restart is required. The reader and the backup agent run independently.
Use a persistent checkout outside Downloads, Desktop and Documents.

The LaunchAgent local.minerva.alexandria runs at login and every five minutes
while logged in and awake. Keep Python, age and the checkout in place.
Check ~/Library/Logs/Minerva/rome.log and rome.err for failures. The first
run is immediate. Scheduled pushes of changed progress are limited to once per
30 minutes until Report.txt exists. Failed pushes retry on the next run.
A separate temporary clone only commits an age-encrypted metadata file on main.
This does not update other local Git checkouts. Fetch before making other pushes.
Git prompts are disabled. A successful remote readback prints Verified on GitHub.
Timestamps and ciphertext sizes are public.

## What is covered

- One recovered Leonardo ledger under ~/ATHENA-Resume-*/ALEXANDRIA and its
  matching source when available. The full encrypted archive stays under
  ~/Minerva-backups. Use the recovery commands in RECOVERY.md.
- ~/ALEXANDRIA/Gibbon/Rome/Progress.sqlite from AthenaRome.py. Each read
  transaction sees committed rows only. The tool validates every passage and
  bookmark against the exact six-volume archive and tests database reconstruction.
  An in-flight passage or changes since the last snapshot may need repeating.
- Private encrypted copies of progress, reader, Gibbon archive, available
  evidence, report, pending draft and extended reading plan under
  ~/Minerva-backups/Rome. Each file is versioned by digest. Preserve these
  separately on another device. Back up the age identity separately offline.
- Public Git holds only encrypted Leonardo metadata and reconstructible Gibbon
  offsets, hashes, model IDs, counts and timestamps. No book text or reflections.
  Both studies must validate for publication. The exact archive and private
  identity are required for Gibbon recovery. No models are included.

## Test a restore

Supply a progress.json-*.age file from the private store or a new combined
checkpoint from checkpoints in Git. Choose a new, empty destination name.

```sh
python3 preserve.py --restore "$CHECKPOINT" --to "$HOME/Rome-recovered"
```

If needed use --book PATH to point to a recovered ATHENA-Gibbon.pyz.
Recover individual private files with age -d -i ~/.config/minerva/identity.txt
and a fresh output path. Never run an unfamiliar recovered program without
checking it. The restore command creates a new Progress.sqlite, without replacing
the live one. Stop the reader, retain the original directory and compare both
before switching. Never mix an old WAL with the restored database.

To suspend scheduled backups for this login run
`launchctl bootout "gui/$(id -u)" "$HOME/Library/LaunchAgents/local.minerva.alexandria.plist"`.
Move that plist outside LaunchAgents to prevent reload at login.
