# MINERVA

A compact, encrypted checkpoint archive for local research and benchmarking.

## Archive policy

- Source books and full reflections are **not** copied; this is a progress and benchmarking archive, not a verbatim research corpus.
- Checkpoints record section coverage, gaps, source/ledger fingerprints, per-section hashes, model identifiers, timestamps, token-limit stops and elapsed times when present in the study log.
- Explicitly selected small UTF-8 benchmark reports, curriculum documents and scripts may be included. Review them before selecting them; never select secret keys, credentials, raw books or private configuration.
- Payloads are compact JSON, compressed with XZ/LZMA, then authenticated-encrypted with age and ASCII-armored. Only encrypted `.json.xz.age` checkpoints belong in the public repository. The timestamp and ciphertext size remain visible.
- Keep the original research ledger and a separate encrypted full disaster-recovery backup. Hashes cannot recover lost text. Never mistake checkpoint coverage for a restored reflection.
- Keep the private age identity outside the repository, with a separate offline recovery copy. Loss of the identity means loss of access to the encrypted archive. Never paste it into chat or commit it.

## Set up on macOS

```sh
brew install age
git clone https://github.com/24gb86mgyr-cmd/Minerva.git ~/Minerva
mkdir -p ~/.config/minerva
chmod 700 ~/.config/minerva
umask 077
test -e ~/.config/minerva/identity.txt || age-keygen -o ~/.config/minerva/identity.txt
chmod 600 ~/.config/minerva/identity.txt
age-keygen -y ~/.config/minerva/identity.txt
```

Record the public recipient, and securely maintain an offline copy of the identity. The public recipient is safe to use for unattended encryption. Git push requires your existing GitHub authentication and configured Git author identity.

## Record a checkpoint

Run from the active study directory (adjust the ledger path for each book).

```sh
RECIPIENT="$(age-keygen -y ~/.config/minerva/identity.txt)"
python3 ~/Minerva/minerva.py checkpoint \
  --ledger "$PWD/ALEXANDRIA/study/77383dbf9d504775/ledger.jsonl" \
  --log "$PWD/resume.log" \
  --recipient "$RECIPIENT" --push
```

Omit `--log` if no timing log is available. Use `--file PATH` for each individually reviewed, small UTF-8 benchmark/curriculum/code file to include. Omit `--push` to stage an encrypted local checkpoint only. Each checkpoint is written under a new filename; no force pushes or remote deletions are performed. A failed push retains the encrypted checkpoint locally.

## Inspect / verify recovery

```sh
python3 ~/Minerva/minerva.py inspect \
  --identity ~/.config/minerva/identity.txt \
  ~/Minerva/checkpoints/EXACT_FILENAME.json.xz.age
```

Substitute an actual checkpoint filename. Compare source and reflection fingerprints against the local ledger. Decryption outputs metadata locally, not to Git. Before deleting anything locally, verify a remote checkpoint can be downloaded and decrypted with the offline identity.

## Operational status

Initial tooling only. Live backup, restore verification and scheduled/automatic checkpoint replication are not active until the owner completes key setup and runs a successful checkpoint. Use a manual snapshot after each milestone until the study engine's commit hook is integrated.

## Full disaster recovery

For encrypted copies of complete study ledgers and matching source texts, see [RECOVERY.md](RECOVERY.md). These archives stay outside the public repository. The metadata checkpoint workflow above remains available.
