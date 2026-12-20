"""Validate and list the public certificates included in the Pages artifact."""
import hashlib
import os
import re
import subprocess
import tempfile
from pathlib import Path

root = Path("_site/kavita/keys")
page = root / "index.html"
active = root / "RPM-GPG-KEY-321st"
primary = root / "FINGERPRINT"
signer = root / "SIGNING-FINGERPRINT"
folders = (root / "staged", root / "archive")
fingerprint = r"[A-F0-9]{40}"


def check(condition, reason):
    if not condition:
        raise SystemExit(reason)


def public_cert(path):
    data = path.read_bytes()
    check(data.startswith(b"-----BEGIN PGP PUBLIC KEY BLOCK-----") and
          data.rstrip().endswith(b"-----END PGP PUBLIC KEY BLOCK-----") and
          data.count(b"-----BEGIN ") == 1 and b"PRIVATE KEY" not in data,
          f"Expected an armored public certificate in {path}")
    raw = subprocess.check_output(
        ["gpg", "--batch", "--no-autostart", "--with-colons", "--show-keys", str(path)])
    rows = [line.split(b":") for line in raw.splitlines()]
    kinds = [r[0] for r in rows]
    check(kinds.count(b"pub") == 1 and not {b"sec", b"ssb"}.intersection(kinds),
          f"Expected exactly one public certificate in {path}")
    return [r[9].decode("ascii") for r in rows if r[0] == b"fpr"]


def marker(path):
    value = path.read_text().rstrip("\n")
    check(re.fullmatch(fingerprint, value), f"Invalid fingerprint file {path}")
    return value


def render():
    check(not root.is_symlink(), "Invalid keys directory")
    for item in root.rglob("*"):
        check(not item.is_symlink(), "Links are forbidden in the public key directory")
        if item.parent == root:
            check(item in (*folders, page, active, primary, signer), f"Unexpected path {item}")
        else:
            check(item.parent in folders and item.is_file(), f"Unexpected path {item}")
    html = page.read_text()
    if any(path.exists() for path in (active, primary, signer)):
        ids = public_cert(active)
        check(ids[0] == marker(primary) and marker(signer) in ids[1:],
              "Active public certificate does not match both fingerprints")
        links = ('<dl class="keys">'
                 '<dt><a href="FINGERPRINT">Primary key</a></dt>'
                 f'<dd><code>{ids[0]}</code></dd>'
                 '<dt><a href="SIGNING-FINGERPRINT">Signing subkey</a></dt>'
                 f'<dd><code>{marker(signer)}</code></dd></dl>'
                 '<a class="action" href="RPM-GPG-KEY-321st" download>Download public key ↓</a>')
    else:
        links = '<p>No certificate is available.</p>'
    check(html.count("<!-- certificate -->") == 1, "Missing certificate placeholder")
    html = html.replace("<!-- certificate -->", links)
    for directory, label in zip(folders, ("upcoming", "archived")):
        links = []
        for path in sorted(directory.iterdir()):
            if path.name == ".gitkeep" and path.stat().st_size == 0:
                continue
            check(re.fullmatch(fingerprint + r"(?:-[a-f0-9]{64})?\.asc", path.name),
                  f"Unexpected certificate filename {path}")
            ids = public_cert(path)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            expected = f"{ids[0]}-{digest}.asc" if label == "archived" else f"{ids[0]}.asc"
            check(path.name == expected, f"Certificate filename mismatch in {path}")
            links.append(f'<li><a href="{path.relative_to(root)}">{ids[0]}</a> '
                         f'(SHA-256 <code>{digest}</code>)</li>')
        if links:
            html = html.replace(f"<p>No {label} certificates.</p>", "<ul>" + "".join(links) + "</ul>")
    page.write_text(html)


with tempfile.TemporaryDirectory() as home:
    os.environ["GNUPGHOME"] = home
    render()
