"""Use age for authenticated encryption; plaintext archives stay in memory."""
from pathlib import Path
import subprocess
from .backup import install_new, sha, stable_read, verify

HEADER = b"age-encryption.org/v1\n"


def run(args, data=None):
    p = subprocess.run(args, input=data, capture_output=True)
    if p.returncode:
        raise ValueError(f"{args[0]} failed: {p.stderr.decode(errors='replace').strip()}")
    return p.stdout


def unseal(ciphertext, identity):
    if not ciphertext.startswith(HEADER):
        raise ValueError("Not an age encrypted recovery archive")
    data = run(["age", "-d", "-i", str(identity)], ciphertext)
    verify(data)
    return data


def save_encrypted(blob, store, identity):
    verify(blob)
    repo = Path(__file__).resolve().parents[1]
    if Path(store).resolve().is_relative_to(repo) or Path(identity).resolve().is_relative_to(repo):
        raise ValueError("Keep recovery stores and age identities outside the repository")
    path = Path(store) / (sha(blob) + ".zip.age")
    if path.exists():
        if unseal(stable_read(path), identity) != blob:
            raise ValueError("Existing checkpoint differs")
        return path
    recipient = run(["age-keygen", "-y", str(identity)]).decode().strip()
    if not recipient or "\n" in recipient:
        raise ValueError("Expected one age recipient")
    ciphertext = run(["age", "-r", recipient], blob)
    # Verify decryption and content before committing a checkpoint.
    if unseal(ciphertext, identity) != blob:
        raise ValueError("Encrypted checkpoint failed round-trip verification")
    try:
        install_new(path, ciphertext)
    except FileExistsError:
        if unseal(stable_read(path), identity) != blob:
            raise ValueError("Concurrent checkpoint differs")
    return path
