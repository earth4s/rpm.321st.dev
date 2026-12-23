"""Regressions for the optional Homepage repository on the existing RPM site."""
import gzip
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import homepage
import packages

PRIMARY = "A"*40
SIGNER = "B"*40


class HomepageTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "metadata"
        self.site = Path(temp.name) / "site"
        self.root.mkdir()
        for folder in ("packages", "wiki"):
            page = self.site / folder
            page.mkdir(parents=True)
            (page / "index.html").write_text("Kavita<!-- homepage -->")
        (self.site / "sitemap.xml").write_text("<urlset></urlset>")

    def fixture(self):
        keys = self.root / "keys"
        keys.mkdir()
        for name, value in (("FINGERPRINT", PRIMARY), ("SIGNING-FINGERPRINT", SIGNER),
                            ("RPM-GPG-KEY-321st", "cert")):
            (keys / name).write_text(value)
        (self.root / "homepage-stable.repo").write_text(
            "[homepage-stable]\nname=321st Homepage stable\n"
            f"baseurl={homepage.URL}/stable/$basearch/\nenabled=1\ngpgcheck=1\nrepo_gpgcheck=1\n"
            f"gpgkey={homepage.URL}/keys/RPM-GPG-KEY-321st\nsslverify=1\n")
        for arch in packages.architectures:
            directory = self.root / "stable" / arch / "repodata"
            directory.mkdir(parents=True)
            entry = (f'<metadata xmlns="http://linux.duke.edu/metadata/common"><package>'
                     f'<name>homepage</name><arch>{arch}</arch><version ver="2.11.0" rel="1"/>'
                     f'<location xml:base="{homepage.RELEASES}/download/v2.11.0/" '
                     f'href="homepage-2.11.0-1.{arch}.rpm"/><time build="1767225600"/>'
                     '<size package="1234"/></package></metadata>')
            data = gzip.compress(entry.encode())
            digest = hashlib.sha256(data).hexdigest()
            filename = f"{digest}-primary.xml.gz"
            (directory / filename).write_bytes(data)
            (directory / "repomd.xml").write_text(
                '<repomd xmlns="http://linux.duke.edu/metadata/repo"><data type="primary">'
                f'<checksum type="sha256">{digest}</checksum>'
                f'<location href="repodata/{filename}"/></data></repomd>')
            (directory / "repomd.xml.asc").write_text("fixture")
            (directory / "other.html").write_text("excluded")
        (self.root / "stable/latest-release").write_text("v2.11.0")

    def render(self):
        with patch.object(homepage, "public_cert", return_value=[PRIMARY, SIGNER]), \
             patch.object(homepage.subprocess, "run"), patch.object(packages, "verify_metadata") as verify:
            homepage.render(self.root, self.site)
            self.assertEqual(verify.call_count, 2)

    def test_no_advertisement_until_first_release(self):
        homepage.render(self.root, self.site)
        self.assertFalse((self.site / "homepage").exists())
        self.assertFalse((self.site / "wiki/homepage").exists())

    def test_valid_stable_only(self):
        self.fixture()
        self.render()
        html = (self.site / "packages/index.html").read_text()
        self.assertIn("Kavita", html)
        self.assertIn("Homepage", html)
        self.assertIn(PRIMARY, (self.site / "wiki/homepage/index.html").read_text())
        self.assertFalse(list(self.site.rglob("other.html")))
        for arch in packages.architectures:
            self.assertIn(f"homepage-2.11.0-1.{arch}.rpm", html)
            self.assertTrue((self.site / "homepage/stable" / arch / "repodata/repomd.xml.asc").exists())

    def test_unsigned_repository_settings_are_rejected(self):
        self.fixture()
        repo = self.root / "homepage-stable.repo"
        repo.write_text(repo.read_text().replace("gpgcheck=1", "gpgcheck=0"))
        with self.assertRaisesRegex(ValueError, "repository configuration"):
            self.render()

    def test_inconsistent_catalog_is_rejected(self):
        self.fixture()
        (self.root / "stable/latest-release").write_text("v2.12.0")
        with self.assertRaisesRegex(ValueError, "Release tag"):
            self.render()

    def test_incomplete_channel_is_rejected(self):
        self.fixture()
        (self.root / "stable/aarch64/repodata/repomd.xml").unlink()
        with self.assertRaises(FileNotFoundError):
            self.render()
        self.assertFalse((self.site / "homepage").exists())
