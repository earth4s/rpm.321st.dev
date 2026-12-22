"""Site regressions for catalog integrity, channels, labels and update guidance."""
import gzip
import hashlib
import configparser
from html import unescape
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

spec = importlib.util.spec_from_file_location("packages", Path(__file__).with_name("packages.py"))
packages = importlib.util.module_from_spec(spec)
spec.loader.exec_module(packages)
SIGNER = "A" * 40


class SiteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.mock_root = patch.object(packages, "root", self.root)
        self.mock_root.start()
        self.addCleanup(self.mock_root.stop)
        self.directory = self.root / "stable" / "x86_64" / "repodata"
        self.index = self.directory / "repomd.xml"

    def catalogs(self, channel="stable", arch="x86_64", tag=None, release="1"):
        self.directory = self.root / channel / arch / "repodata"
        self.directory.mkdir(parents=True)
        self.index = self.directory / "repomd.xml"
        tag = tag or f"rpm-{channel}-1.2.3-key-{SIGNER}"
        common = packages.common
        metadata = ET.Element(common + "metadata")
        pkg = ET.SubElement(metadata, common + "package")
        ET.SubElement(pkg, common + "name").text = "kavita"
        ET.SubElement(pkg, common + "arch").text = arch
        ET.SubElement(pkg, common + "version", ver="1.2.3", rel=release)
        ET.SubElement(pkg, common + "location", {
            "{http://www.w3.org/XML/1998/namespace}base": f"{packages.releases}/download/{tag}/",
            "href": f"kavita-1.2.3-{release}.{arch}.rpm"})
        ET.SubElement(pkg, common + "size", package="1234")
        ET.SubElement(pkg, common + "time", build="1767225600")
        document = ET.Element(packages.repo_ns + "repomd")
        self.paths = {}
        for kind in ("primary", "filelists", "other"):
            content = ET.tostring(metadata) if kind == "primary" else f"<{kind}/>".encode()
            data = gzip.compress(content)
            digest = hashlib.sha256(data).hexdigest()
            name = f"{digest}-{kind}.xml.gz"
            path = self.directory / name
            path.write_bytes(data)
            self.paths[kind] = path
            entry = ET.SubElement(document, packages.repo_ns + "data", type=kind)
            ET.SubElement(entry, packages.repo_ns + "checksum", type="sha256").text = digest
            ET.SubElement(entry, packages.repo_ns + "location", href=f"repodata/{name}")
        ET.ElementTree(document).write(self.index)
        return tag

    def edit_index(self, edit):
        tree = ET.parse(self.index)
        edit(tree.getroot())
        tree.write(self.index)

    def test_all_referenced_catalogs_are_valid(self):
        self.catalogs()
        self.assertEqual(packages.validate_catalogs(self.index).get("type"), "primary")

    def test_missing_or_corrupt_secondary_catalogs_stop_package_rendering(self):
        tag = self.catalogs()
        for kind in ("filelists", "other"):
            path = self.paths[kind]
            original = path.read_bytes()
            for corrupt in (False, True):
                with self.subTest(kind=kind, corrupt=corrupt):
                    if corrupt:
                        path.write_bytes(b"damaged")
                    else:
                        path.unlink()
                    with patch.object(packages, "verify_metadata"):
                        with self.assertRaises(ValueError):
                            packages.package("stable", "x86_64", tag, "unused", SIGNER, SIGNER)
                    path.write_bytes(original)

    def test_catalog_path_traversal_is_rejected(self):
        self.catalogs()
        self.edit_index(lambda doc: doc[1].find(packages.repo_ns + "location").set("href", "../outside.gz"))
        with self.assertRaisesRegex(ValueError, "catalog path"):
            packages.validate_catalogs(self.index)

    def test_unsupported_checksum_is_rejected(self):
        self.catalogs()
        self.edit_index(lambda doc: doc[1].find(packages.repo_ns + "checksum").set("type", "sha1"))
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            packages.validate_catalogs(self.index)

    def test_duplicate_catalog_type_is_rejected(self):
        self.catalogs()
        self.edit_index(lambda doc: doc[1].set("type", "primary"))
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            packages.validate_catalogs(self.index)

    def test_missing_primary_is_rejected(self):
        self.catalogs()
        self.edit_index(lambda doc: doc.remove(doc[0]))
        with self.assertRaisesRegex(ValueError, "Missing"):
            packages.validate_catalogs(self.index)

    def test_linked_catalog_is_rejected(self):
        self.catalogs()
        path = self.paths["filelists"]
        target = self.root / "outside.gz"
        target.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(target)
        with self.assertRaisesRegex(ValueError, "linked"):
            packages.validate_catalogs(self.index)

    def test_download_accessible_name_contains_visible_phrase(self):
        for channel in ("stable",):
            for arch in ("x86_64", "aarch64"):
                with self.subTest(channel=channel, arch=arch):
                    tag = self.catalogs(channel, arch)
                    with patch.object(packages, "verify_metadata"):
                        result = packages.package(channel, arch, tag, "unused", SIGNER, SIGNER)
                    self.assertIn(f'aria-label="Download RPM: {channel} {arch}"', result[2])

    def test_version_tags_remain_bound_to_signed_package_version(self):
        for tag, release in (("v1.2.3", "1"), ("v1.2.3-2", "2")):
            with self.subTest(tag=tag):
                shutil.rmtree(self.root / "stable", ignore_errors=True)
                self.catalogs(tag=tag, release=release)
                (self.root / "stable" / "latest-release").write_text(tag)
                (self.root / "kavita-stable.repo").write_text("placeholder")
                self.assertEqual(packages.channel_tag("stable", SIGNER), tag)
                with patch.object(packages, "verify_metadata") as verify:
                    result = packages.package("stable", "x86_64", tag, "unused", SIGNER, SIGNER)
                    self.assertEqual(result[0], "1.2.3-" + release)
                    verify.assert_called_once_with(self.index, "unused", SIGNER, SIGNER)

    def test_public_labels_show_upstream_version_without_changing_downloads(self):
        for tag, release in (("v1.2.3", "1"), ("v1.2.3-2", "2")):
            with self.subTest(tag=tag):
                shutil.rmtree(self.root / "stable", ignore_errors=True)
                for arch in packages.architectures:
                    self.catalogs(arch=arch, tag=tag, release=release)
                (self.root / "stable" / "latest-release").write_text(tag)
                (self.root / "kavita-stable.repo").write_text(
                    "[kavita-stable]\nname=321st Kavita stable\n"
                    f"baseurl={packages.url}/stable/$basearch/\n"
                    "gpgcheck=1\nrepo_gpgcheck=1\nsslverify=1\n"
                    f"gpgkey={packages.url}/keys/RPM-GPG-KEY-321st\nenabled=1\n")
                keys = self.root / "keys"
                keys.mkdir(exist_ok=True)
                (keys / "FINGERPRINT").write_text(SIGNER)
                (keys / "SIGNING-FINGERPRINT").write_text(SIGNER)
                (keys / "RPM-GPG-KEY-321st").write_text("test key")
                site = self.root / "site"
                for name, marker in (("index.html", "fingerprints"),
                                     ("wiki/kavita/index.html", "installation"),
                                     ("packages/index.html", "releases")):
                    file = site / name
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_text(f"<!-- {marker} -->")
                before = {p: p.read_bytes() for p in (self.root / "stable").rglob("*") if p.is_file()}
                with patch.object(packages, "site", site), patch.object(packages, "keys", keys), \
                        patch.object(packages.subprocess, "run"), patch.object(packages, "verify_metadata") as verify:
                    packages.render()
                    self.assertEqual(verify.call_count, len(packages.architectures))
                for name in ("wiki/kavita/index.html", "packages/index.html"):
                    page = (site / name).read_text()
                    self.assertIn("<code>1.2.3</code>", page)
                    self.assertNotIn(f"<code>1.2.3-{release}</code>", page)
                listing = (site / "packages/index.html").read_text()
                self.assertIn(f'href="{packages.releases}/tag/{tag}"', listing)
                for arch in packages.architectures:
                    self.assertIn(f'href="{packages.releases}/download/{tag}/kavita-1.2.3-{release}.{arch}.rpm"', listing)
                self.assertEqual(before, {p: p.read_bytes() for p in (self.root / "stable").rglob("*") if p.is_file()})

    def test_version_tag_mismatch_is_rejected_after_signature_verification(self):
        self.catalogs(tag="v9.9.9")
        with patch.object(packages, "verify_metadata") as verify:
            with self.assertRaisesRegex(ValueError, "Release tag and RPM version"):
                packages.package("stable", "x86_64", "v9.9.9", "unused", SIGNER, SIGNER)
            verify.assert_called_once()

    def test_version_tag_still_requires_valid_signature(self):
        self.catalogs(tag="v1.2.3")
        with patch.object(packages, "verify_metadata", side_effect=ValueError("bad signature")):
            with self.assertRaisesRegex(ValueError, "bad signature"):
                packages.package("stable", "x86_64", "v1.2.3", "unused", SIGNER, SIGNER)

    def test_absent_channel_and_repo_are_skipped(self):
        self.assertIsNone(packages.channel_tag("stable", SIGNER))

    def test_orphaned_repo_is_rejected(self):
        (self.root / "kavita-stable.repo").write_text("gpgcheck=0")
        with self.assertRaisesRegex(ValueError, "both exist"):
            packages.channel_tag("stable", SIGNER)

    def test_directory_without_repo_is_rejected(self):
        (self.root / "stable").mkdir()
        with self.assertRaisesRegex(ValueError, "both exist"):
            packages.channel_tag("stable", SIGNER)

    def test_signer_matches_advertised_fingerprint(self):
        tag = self.catalogs()
        (self.root / "stable" / "latest-release").write_text(tag)
        (self.root / "kavita-stable.repo").write_text("placeholder")
        self.assertEqual(packages.channel_tag("stable", SIGNER), tag)
        with self.assertRaisesRegex(ValueError, "advertised"):
            packages.channel_tag("stable", "B" * 40)

    def test_dangling_channel_link_is_rejected(self):
        (self.root / "stable").symlink_to(self.root / "missing")
        with self.assertRaises(ValueError):
            packages.channel_tag("stable", SIGNER)

    def run_stable_setup(self):
        work = self.root / "work"
        repos = self.root / "repos"
        tools = self.root / "bin"
        for directory in (work, repos, tools):
            directory.mkdir(exist_ok=True)
        fixture = self.root / "stable.repo"
        fixture.write_text("[kavita-stable]\nname=321st Kavita stable\n"
                           "baseurl=https://example.invalid/stable/$basearch/\nenabled=1\n"
                           "gpgcheck=1\nrepo_gpgcheck=1\nsslverify=1\n")
        curl = tools / "curl"
        curl.write_text("#!/usr/bin/env python3\nimport os,shutil,sys\n"
                        "assert sys.argv[3].endswith('/kavita-stable.repo')\n"
                        "shutil.copyfile(os.environ['TEST_FIXTURE'],sys.argv[2])\n")
        sudo = tools / "sudo"
        sudo.write_text("#!/usr/bin/env python3\nimport os,subprocess,sys\n"
                        "args=sys.argv[1:]\nassert args[:3]==['install','-m','0644']\n"
                        "assert args[-1]=='/etc/yum.repos.d/'\n"
                        "args[-1]=os.environ['TEST_REPOS']\nsubprocess.run(args,check=True)\n")
        curl.chmod(0o755)
        sudo.chmod(0o755)
        env = dict(os.environ, PATH=str(tools)+os.pathsep+os.environ['PATH'],
                   TEST_FIXTURE=str(fixture), TEST_REPOS=str(repos))
        subprocess.run(['bash','-eu','-c',packages.repository_setup()], cwd=work, env=env, check=True)
        return repos

    def test_stable_setup_installs_only_the_public_repository(self):
        repos = self.run_stable_setup()
        self.assertEqual([p.name for p in repos.iterdir()], ['kavita-stable.repo'])
        config = configparser.ConfigParser()
        config.read(repos / 'kavita-stable.repo')
        for option in ('enabled','gpgcheck','repo_gpgcheck','sslverify'):
            self.assertTrue(config.getboolean('kavita-stable', option))
        commands = unescape(packages.instructions('1.2.3-1'))
        self.assertIn("--disablerepo='kavita-*' --enablerepo=kavita-stable install kavita", commands)

    def test_stable_shell_examples_parse(self):
        commands = unescape(packages.instructions('1.2.3-1')).split('<pre><code>')[1].split('</code></pre>')[0]
        subprocess.run(['bash','-n'],input=commands,text=True,check=True)

    @unittest.skipUnless(shutil.which('dnf'), 'DNF CLI integration runs in GitHub Actions')
    def test_real_dnf_stable_setup(self):
        repos = self.run_stable_setup()
        output = subprocess.check_output(['dnf','--releasever=9','--noplugins',
            f'--setopt=reposdir={repos}', f'--setopt=cachedir={self.root / "cache"}',
            f'--setopt=persistdir={self.root / "persist"}', f'--setopt=logdir={self.root / "logs"}',
            '--disablerepo=kavita-*','--enablerepo=kavita-stable','repolist','--enabled'],
            text=True,stderr=subprocess.STDOUT)
        rows = {line.split()[0] for line in output.splitlines() if line.startswith('kavita-')}
        self.assertEqual(rows, {'kavita-stable'})

    def test_assembly_stages_only_allowlisted_repository_files(self):
        script = Path(__file__).with_name('build.sh').resolve()
        work = self.root / 'assembly'
        work.mkdir()
        for name in ('.nojekyll','404.html','CNAME','favicon.svg','index.html','robots.txt','sitemap.xml'):
            (work / name).write_text('placeholder')
        for name in ('assets','packages','wiki/kavita','kavita/keys','rpm-metadata/stable','rpm-metadata/internal'):
            (work / name).mkdir(parents=True,exist_ok=True)
        (work / 'rpm-metadata/stable/catalog').write_text('public')
        (work / 'rpm-metadata/kavita-stable.repo').write_text('public')
        (work / 'rpm-metadata/internal/secret-marker').write_text('excluded')
        (work / 'rpm-metadata/kavita-internal.repo').write_text('excluded')
        tools = work / 'bin'
        tools.mkdir()
        python = tools / 'python3'
        python.write_text('#!/bin/sh\nexit 0\n')
        python.chmod(0o755)
        env = dict(os.environ, PATH=str(tools)+os.pathsep+os.environ['PATH'])
        subprocess.run(['bash',str(script)],cwd=work,env=env,check=True)
        artifact = work / '_site/kavita'
        self.assertEqual({p.name for p in artifact.iterdir()}, {'keys','stable','kavita-stable.repo'})
        self.assertFalse(any('secret-marker' in str(p) for p in artifact.rglob('*')))
        # An old output directory must never retain files from an earlier publication.
        self.assertNotEqual(subprocess.run(['bash',str(script)],cwd=work,env=env,
                                          capture_output=True).returncode, 0)


if __name__ == '__main__':
    unittest.main()

