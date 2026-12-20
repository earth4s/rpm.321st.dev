"""Build the installation and download pages from the published DNF catalog."""
import gzip
import hashlib
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from html import escape
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree as ET

site = Path("_site")
root = site / "kavita"
keys = root / "keys"
releases = "https://github.com/earth4s/KavitaRPM/releases"
url = "https://rpm.321st.dev/kavita"
repo_ns = "{http://linux.duke.edu/metadata/repo}"
common = "{http://linux.duke.edu/metadata/common}"
architectures = {"x86_64": "x86_64", "aarch64": "ARM64 (aarch64)"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify_metadata(xml, home, signer, primary):
    status = subprocess.check_output([
        "gpg", "--homedir", home, "--batch", "--no-default-keyring",
        "--keyring", str(Path(home) / "public.gpg"), "--status-fd", "1",
        "--verify", str(xml) + ".asc", xml,
    ], text=True)
    records = [line.split()[1:] for line in status.splitlines()
               if line.startswith("[GNUPG:] ")]
    # VALIDSIG confirms the signature math, not the current validity of the key.
    # Do not reject KEYEXPIRED alone: GPG also emits it for unused old subkeys.
    rejected = {"EXPKEYSIG", "REVKEYSIG", "EXPSIG", "BADSIG", "ERRSIG",
                "KEYREVOKED", "NO_PUBKEY", "NODATA", "FAILURE", "ERROR"}
    failures = sorted({record[0] for record in records if record and record[0] in rejected})
    require(not failures, f"Unacceptable signature for {xml}: {', '.join(failures)}")
    require(sum(record[0] == "GOODSIG" for record in records if record) == 1,
            f"Missing or ambiguous good signature for {xml}")
    valid = [line.split() for line in status.splitlines() if line.startswith("[GNUPG:] VALIDSIG ")]
    require(len(valid) == 1 and valid[0][2] == signer and valid[0][-1] == primary,
            f"Unexpected signer for {xml}")


def validate_catalogs(index):
    """Check every catalog against the already verified metadata index."""
    entries = ET.parse(index).findall(f"{repo_ns}data")
    types = [entry.get("type") for entry in entries]
    require(entries and all(types) and len(types) == len(set(types))
            and types.count("primary") == 1, "Missing or ambiguous metadata catalogs")
    for entry in entries:
        checksum = entry.find(f"{repo_ns}checksum")
        location = entry.find(f"{repo_ns}location")
        require(checksum is not None and location is not None, "Incomplete metadata entry")
        algorithm = checksum.get("type")
        require(algorithm in {"sha256", "sha512"}, "Unsupported catalog checksum")
        digest = checksum.text or ""
        require(re.fullmatch(f"[0-9a-f]{{{hashlib.new(algorithm).digest_size * 2}}}", digest),
                "Invalid catalog checksum")
        href = location.get("href", "")
        path = PurePosixPath(href)
        require(len(path.parts) == 2 and path.parts[0] == "repodata"
                and path.parts[1] not in {".", ".."} and str(path) == href,
                "Unexpected catalog path")
        catalog = index.parent / path.parts[1]
        require(catalog.is_file() and not catalog.is_symlink(), f"Missing or linked catalog: {href}")
        require(hashlib.new(algorithm, catalog.read_bytes()).hexdigest() == digest,
                f"Catalog checksum mismatch: {href}")
    return entries[types.index("primary")]


def package(channel, arch, tag, home, primary):
    directory = root / channel / arch / "repodata"
    index = directory / "repomd.xml"
    require(all(not path.is_symlink() for path in
                (root / channel, root / channel / arch, directory, index)),
            "Linked metadata paths are forbidden")
    verify_metadata(index, home, tag.rsplit("-key-", 1)[1], primary)
    entry = validate_catalogs(index)
    checksum = entry.find(f"{repo_ns}checksum")
    digest = checksum.text
    require(checksum.get("type") == "sha256" and re.fullmatch("[0-9a-f]{64}", digest),
            "Invalid catalog checksum")
    filename = f"{digest}-primary.xml.gz"
    require(entry.find(f"{repo_ns}location").get("href") == f"repodata/{filename}",
            "Unexpected catalog path")
    data = (directory / filename).read_bytes()
    require(hashlib.sha256(data).hexdigest() == digest, "Catalog checksum mismatch")
    pkg, = ET.fromstring(gzip.decompress(data)).findall(f"{common}package")
    require(pkg.findtext(f"{common}name") == "kavita" and pkg.findtext(f"{common}arch") == arch,
            "Unexpected package or architecture")
    version = pkg.find(f"{common}version")
    evr = f"{version.attrib['ver']}-{version.attrib['rel']}"
    require(re.fullmatch(r"[0-9]+(?:\.[0-9]+)*-[A-Za-z0-9._]+", evr), "Invalid package version")
    location = pkg.find(f"{common}location")
    base = f"{releases}/download/{tag}/"
    rpm = f"kavita-{evr}.{arch}.rpm"
    require(location.get("{http://www.w3.org/XML/1998/namespace}base") == base
            and location.get("href") == rpm, "Release and catalog disagree")
    size = int(pkg.find(f"{common}size").attrib["package"]) / (1024 ** 2)
    built = datetime.fromtimestamp(int(pkg.find(f"{common}time").attrib["build"]), timezone.utc)
    return evr, built.date(), f'<a href="{base}{rpm}" aria-label="Download RPM: {channel} {arch}">Download RPM ↓</a> <small>{size:.1f} MiB</small>'


def repository_setup(channel):
    """Enable the selected channel and disable the other without downloading it."""
    require(channel in {"stable", "nightly"}, "Unknown release channel")
    other = "nightly" if channel == "stable" else "stable"
    disabled = (f"[kavita-{other}]\nname=321st Kavita {other}\n"
                f"baseurl={url}/{other}/$basearch/\nenabled=0\n"
                f"gpgcheck=1\nrepo_gpgcheck=1\nsslverify=1\n"
                f"gpgkey={url}/keys/RPM-GPG-KEY-321st\n")
    return (f"curl -fsSLo kavita-{channel}.repo {url}/kavita-{channel}.repo &&\n"
            f"sed -i 's/^enabled=[01]$/enabled=1/' kavita-{channel}.repo &&\n"
            f"cat > kavita-{other}.repo <<'KAVITA_DISABLED_REPOSITORY' &&\n"
            f"{disabled}KAVITA_DISABLED_REPOSITORY\n"
            "sudo install -m 0644 kavita-stable.repo kavita-nightly.repo /etc/yum.repos.d/")


def instructions(channel, version):
    if channel == "stable":
        note = ("Recommended for regular use. These commands enable stable and disable nightly "
                "persistently on this machine, replacing both local 321st repository files. "
                "For an existing nightly database, use a compatible backup or a new configuration; "
                "do not reopen a newer database with an older build.")
        install = ("sudo dnf --refresh --disablerepo='kavita-nightly*' "
                   "--enablerepo=kavita-stable install kavita")
    else:
        note = ("Experimental builds from develop. These commands enable nightly and disable "
                "stable persistently on this machine, including for later ordinary DNF upgrades. "
                "They replace the local 321st stable and nightly repository files. "
                "Do not downgrade a database that a newer build has migrated.")
        install = f"sudo dnf --refresh --disablerepo='kavita-stable*' --enablerepo=kavita-nightly install \\\n  kavita-{version}"
    repo = f"kavita-{channel}.repo"
    commands = repository_setup(channel) + " &&\n" + install
    updates = ""
    if channel == "nightly":
        upgrade = ('sudo systemctl stop kavita.service &&\n'
                   'sudo install -d -m 0700 /var/backups/kavita &&\n'
                   'sudo tar -C /var/lib/kavita -czf '
                   '"/var/backups/kavita/config-$(date -u +%Y%m%dT%H%M%SZ).tar.gz" config &&\n'
                   "sudo dnf --refresh --disablerepo='kavita-stable*' "
                   '--enablerepo=kavita-nightly upgrade kavita &&\n'
                   'sudo systemctl start kavita.service')
        upgrade = repository_setup(channel) + " &&\n" + upgrade
        updates = (f'<h4>Update an installed nightly build</h4>'
                   '<p>For an existing nightly installation, first save the nightly channel choice '
                   'locally. Then stop Kavita, back up its configuration and database, and update '
                   'using only the nightly channel. Later ordinary DNF upgrades will also use nightly. '
                   'Keep backups private and do not restore a newer database into an older build.</p>'
                   f'<pre><code>{escape(upgrade)}</code></pre>'
                   '<p>If a step fails, Kavita remains stopped. Resolve the error before restarting.</p>')
    return f"""<section id="{channel}" class="build">
      <h3>{channel.title()}</h3>
      <div class="version"><code>{version}</code> <a href="/kavita/{repo}" download>Download .repo ↓</a></div>
      <p>{note}</p>
      <pre><code>{escape(commands)}</code></pre>
      {updates}
    </section>"""


def channel_tag(channel, signer):
    directory = root / channel
    repo = root / f"kavita-{channel}.repo"
    present = directory.exists() or directory.is_symlink()
    repo_present = repo.exists() or repo.is_symlink()
    require(present == repo_present, f"Channel directory and .repo file must both exist: {channel}")
    if not present:
        return None
    require(directory.is_dir() and not directory.is_symlink()
            and repo.is_file() and not repo.is_symlink(), f"Invalid channel paths: {channel}")
    tag = (directory / "latest-release").read_text().strip()
    require(re.fullmatch(fr"rpm-{channel}-[A-Za-z0-9.-]+-key-[A-F0-9]{{40}}", tag),
            "Unexpected release tag")
    require(tag.rsplit("-key-", 1)[1] == signer,
            f"Metadata signer does not match advertised signing fingerprint: {channel}")
    return tag


def render():
    panels, listings = [], []
    with tempfile.TemporaryDirectory() as home:
        primary = (keys / "FINGERPRINT").read_text().strip()
        signer = (keys / "SIGNING-FINGERPRINT").read_text().strip()
        subprocess.run(["gpg", "--homedir", home, "--batch", "--dearmor",
                        "-o", str(Path(home) / "public.gpg"), keys / "RPM-GPG-KEY-321st"], check=True)
        for channel in ("stable", "nightly"):
            tag = channel_tag(channel, signer)
            if tag is None:
                continue
            repo = f"kavita-{channel}.repo"
            config = (root / repo).read_text().splitlines()
            expected = {f"name=321st Kavita {channel}", f"baseurl={url}/{channel}/$basearch/",
                        "gpgcheck=1", "repo_gpgcheck=1", "sslverify=1",
                        f"gpgkey={url}/keys/RPM-GPG-KEY-321st", f"enabled={int(channel == 'stable')}"}
            require(len(config) == len(expected) + 1 and config[0] == f"[kavita-{channel}]"
                    and set(config[1:]) == expected, "Unexpected repository configuration")
            builds = {arch: package(channel, arch, tag, home, primary) for arch in architectures}
            versions = {item[0] for item in builds.values()}
            require(len(versions) == 1, f"Version mismatch for {channel}")
            version = versions.pop()
            date = max(item[1] for item in builds.values())
            panels.append(instructions(channel, version))
            downloads = "".join(f"<tr><th scope='row'>{label}</th><td>{builds[arch][2]}</td></tr>"
                                for arch, label in architectures.items())
            label = "Enabled by default" if channel == "stable" else "Opt-in"
            listings.append(f"""<section id="{channel}" class="release">
              <div class="version"><h2>{channel.title()}</h2><span>{label}</span></div>
              <code>{version}</code>
              <p>Built <time datetime="{date}">{date:%b %d, %Y}</time> UTC</p>
              <table aria-label="{channel.title()} downloads"><tbody>{downloads}</tbody></table>
              <div class="links"><a href="/#{channel}">Install with DNF →</a>
                <a href="/kavita/{repo}" download>Download .repo ↓</a>
                <a href="{releases}/tag/{tag}">GitHub release</a></div>
            </section>""")
    require(panels, "No published packages found")
    for path, elements in [
        ("index.html", {"installation": "\n".join(panels),
                        "fingerprints": (f'<dl class="keys"><dt>Primary key</dt><dd><code>{primary}</code></dd>'
                                         f'<dt>Signing subkey</dt><dd><code>{signer}</code></dd></dl>')}),
        ("packages/index.html", {"releases": '<div class="listings">' + "".join(listings) + "</div>"})
    ]:
        page = site / path
        html = page.read_text()
        for name, content in elements.items():
            marker = f"<!-- {name} -->"
            require(html.count(marker) == 1, f"Missing {name} placeholder")
            html = html.replace(marker, content)
        page.write_text(html)


if __name__ == "__main__":
    render()
