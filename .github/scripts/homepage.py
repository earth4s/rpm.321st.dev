"""Stage Homepage only when both stable catalogs are present and verified."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from xml.etree import ElementTree as ET

from packages import architectures, package, require, repo_ns
from public_keys import marker, public_cert
from key_presentation import fingerprint_card

RELEASES = "https://github.com/earth4s/homepage/releases"
URL = "https://rpm.321st.dev/homepage"


def verify(source, home):
    keys = source / "keys"
    primary = marker(keys / "FINGERPRINT")
    signer = marker(keys / "SIGNING-FINGERPRINT")
    cert = keys / "RPM-GPG-KEY-321st"
    ids = public_cert(cert)
    require(ids[0] == primary and signer in ids[1:], "Homepage key mismatch")
    subprocess.run(["gpg", "--homedir", home, "--batch", "--dearmor",
                    "-o", str(Path(home) / "public.gpg"), cert], check=True)
    tag = (source / "stable/latest-release").read_text().strip()
    require(re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[1-9][0-9]*)?", tag), "Invalid Homepage release")
    config = (source / "homepage-stable.repo").read_text().splitlines()
    expected = {"name=321st Homepage stable", f"baseurl={URL}/stable/$basearch/",
                "gpgcheck=1", "repo_gpgcheck=1", "sslverify=1", "enabled=1",
                f"gpgkey={URL}/keys/RPM-GPG-KEY-321st"}
    require(len(config) == 8 and config[0] == "[homepage-stable]" and set(config[1:]) == expected,
            "Unexpected Homepage repository configuration")
    builds = {arch: package("stable", arch, tag, home, primary, signer, name="homepage",
                            base_path=source, release_url=RELEASES) for arch in architectures}
    require(len({item[0] for item in builds.values()}) == 1, "Homepage version mismatch")
    return primary, tag, builds


def render(source, site):
    require(not source.is_symlink() and not any(p.is_symlink() for p in source.rglob("*")),
            "Linked paths in Homepage metadata")
    if not any((source / name).exists() for name in ("stable", "keys", "homepage-stable.repo")):
        return
    with tempfile.TemporaryDirectory() as home:
        primary, tag, builds = verify(source, home)
    dest = site / "homepage"
    (dest / "keys").mkdir(parents=True)
    for name in ("FINGERPRINT", "SIGNING-FINGERPRINT", "RPM-GPG-KEY-321st"):
        shutil.copyfile(source / "keys" / name, dest / "keys" / name)
    shutil.copyfile(source / "homepage-stable.repo", dest / "homepage-stable.repo")
    rows = []
    for arch, label in architectures.items():
        relative = Path("stable") / arch / "repodata"
        directory = source / relative
        (dest / relative).mkdir(parents=True)
        # Only expose catalogs referenced by the verified index.
        paths = [node.attrib["href"].split("/")[1] for node in
                 ET.parse(directory / "repomd.xml").findall(f"{repo_ns}data/{repo_ns}location")]
        for name in ["repomd.xml", "repomd.xml.asc", *paths]:
            require(re.fullmatch(r"[a-f0-9]+-[a-z0-9_.-]+\.gz|repomd\.xml(?:\.asc)?", name),
                    "Unexpected Homepage metadata file")
            shutil.copyfile(directory / name, dest / relative / name)
        rows.append(f"<tr><th scope='row'>{label}</th><td>{builds[arch][2]}</td></tr>")
    version = tag.split("-")[0][1:]
    listing = f"""<section id="homepage" aria-labelledby="homepage-title">
      <h2 id="homepage-title">Homepage</h2>
      <p>A self-hosted services dashboard. <a href="/wiki/homepage/">Installation and package guide →</a></p>
      <div class="listings"><section class="release" id="homepage-stable">
        <div class="version"><h2>Stable</h2><span>Stable release</span></div>
        <code>{version}</code>
        <table aria-label="Homepage downloads"><tbody>{''.join(rows)}</tbody></table>
        <div class="links"><a href="/wiki/homepage/">Install with DNF →</a>
          <a href="/homepage/homepage-stable.repo" download>Download .repo ↓</a>
          <a href="{RELEASES}/tag/{tag}">GitHub release</a></div>
      </section></div>
    </section>"""
    wiki = """<article class="release">
      <h2><a href="/wiki/homepage/">Homepage</a></h2>
      <p>A self-hosted dashboard for services and bookmarks.</p>
      <div class="links"><a href="/wiki/homepage/">Read the Homepage guide →</a>
        <a href="/packages/#homepage">Package downloads →</a></div>
    </article>"""
    for name, html in (("packages", listing), ("wiki", wiki)):
        page = site / name / "index.html"
        body = page.read_text()
        require(body.count("<!-- homepage -->") == 1, "Missing Homepage placeholder")
        page.write_text(body.replace("<!-- homepage -->", html))
    guide = site / "wiki/homepage"
    guide.mkdir()
    template = Path(__file__).with_name("homepage.html").read_text()
    (guide / "index.html").write_text(template.replace("<!-- fingerprint -->",
                                          fingerprint_card(primary, "homepage-gpg-fingerprint")))
    sitemap = site / "sitemap.xml"
    sitemap.write_text(sitemap.read_text().replace("</urlset>",
        "  <url><loc>https://rpm.321st.dev/wiki/homepage/</loc></url>\n</urlset>"))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home:
        os.environ["GNUPGHOME"] = home
        render(Path("homepage-metadata"), Path("_site"))
