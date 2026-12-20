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

    def catalogs(self, channel="stable", arch="x86_64"):
        self.directory = self.root / channel / arch / "repodata"
        self.directory.mkdir(parents=True)
        self.index = self.directory / "repomd.xml"
        tag = f"rpm-{channel}-1.2.3-key-{SIGNER}"
        common = packages.common
        metadata = ET.Element(common + "metadata")
        pkg = ET.SubElement(metadata, common + "package")
        ET.SubElement(pkg, common + "name").text = "kavita"
        ET.SubElement(pkg, common + "arch").text = arch
        ET.SubElement(pkg, common + "version", ver="1.2.3", rel="1")
        ET.SubElement(pkg, common + "location", {
            "{http://www.w3.org/XML/1998/namespace}base": f"{packages.releases}/download/{tag}/",
            "href": f"kavita-1.2.3-1.{arch}.rpm"})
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
                            packages.package("stable", "x86_64", tag, "unused", SIGNER)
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
        for channel in ("stable", "nightly"):
            for arch in ("x86_64", "aarch64"):
                with self.subTest(channel=channel, arch=arch):
                    tag = self.catalogs(channel, arch)
                    with patch.object(packages, "verify_metadata"):
                        result = packages.package(channel, arch, tag, "unused", SIGNER)
                    self.assertIn(f'aria-label="Download RPM: {channel} {arch}"', result[2])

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

    def test_nightly_update_stops_backs_up_upgrades_and_restarts(self):
        text = unescape(packages.instructions("nightly", "1.2.3-1"))
        stages = ["systemctl stop", "tar -C /var/lib/kavita", "upgrade kavita", "systemctl start"]
        positions = [text.index(stage) for stage in stages]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("--disablerepo='kavita-stable*' --enablerepo=kavita-nightly upgrade kavita", text)
        self.assertIn("install -d -m 0700 /var/backups/kavita", text)
        self.assertIn("Later ordinary DNF upgrades will also use nightly", text)
        self.assertIn("&&", text)

    def test_generated_shell_examples_parse(self):
        for channel in ("stable", "nightly"):
            text = packages.instructions(channel, "1.2.3-1")
            for command in text.split("<pre><code>")[1:]:
                command = unescape(command.split("</code></pre>")[0])
                subprocess.run(["bash", "-n"], input=command, text=True, check=True)

    def run_repository_setup(self, existing_stable=False, existing_nightly=False,
                             selected="nightly", published=("stable", "nightly")):
        work = self.root / "work"
        fixtures = self.root / "downloads"
        repos = self.root / "repos"
        tools = self.root / "bin"
        for directory in (work, fixtures, repos, tools):
            directory.mkdir(exist_ok=True)
        for path in fixtures.glob("*.repo"):
            path.unlink()
        for channel, enabled in (("stable", 1), ("nightly", 0)):
            text = (f"[kavita-{channel}]\nname=321st Kavita {channel}\n"
                    f"baseurl=https://example.invalid/{channel}/$basearch/\n"
                    f"enabled={enabled}\ngpgcheck=1\nrepo_gpgcheck=1\nsslverify=1\n")
            if channel in published:
                (fixtures / f"kavita-{channel}.repo").write_text(text)
            if (channel == "stable" and existing_stable) or (channel == "nightly" and existing_nightly):
                (repos / f"kavita-{channel}.repo").write_text(text.replace("enabled=0", "enabled=1"))
        # Execute the real sed/install operations in a disposable repository directory.
        # Curl only copies fixtures; sudo only redirects install's destination.
        curl = tools / "curl"
        curl.write_text("#!/usr/bin/env python3\nimport os,shutil,sys\n"
                        "shutil.copyfile(os.path.join(os.environ['TEST_DOWNLOADS'], "
                        "sys.argv[3].rsplit('/', 1)[1]), sys.argv[2])\n")
        sudo = tools / "sudo"
        sudo.write_text("#!/usr/bin/env python3\nimport os,subprocess,sys\n"
                        "args=sys.argv[1:]\n"
                        "assert args[:3] == ['install', '-m', '0644']\n"
                        "assert args[-1] == '/etc/yum.repos.d/'\n"
                        "args[-1]=os.environ['TEST_REPOS']\n"
                        "subprocess.run(args,check=True)\n")
        curl.chmod(0o755)
        sudo.chmod(0o755)
        env = dict(os.environ, PATH=str(tools) + os.pathsep + os.environ["PATH"],
                   TEST_DOWNLOADS=str(fixtures), TEST_REPOS=str(repos))
        subprocess.run(["bash", "-eu", "-c", packages.repository_setup(selected)],
                       cwd=work, env=env, check=True)
        config = configparser.ConfigParser()
        config.read([str(path) for path in repos.glob("*.repo")])
        return config, repos

    def test_nightly_selection_is_persistent_for_fresh_and_existing_setups(self):
        for stable, nightly in ((False, False), (True, False), (False, True), (True, True)):
            with self.subTest(stable=stable, nightly=nightly):
                config, _ = self.run_repository_setup(stable, nightly)
                self.assertFalse(config.getboolean("kavita-stable", "enabled"))
                self.assertTrue(config.getboolean("kavita-nightly", "enabled"))
                for channel in ("stable", "nightly"):
                    for option in ("gpgcheck", "repo_gpgcheck", "sslverify"):
                        self.assertTrue(config.getboolean(f"kavita-{channel}", option))
                # A second invocation also preserves the saved choice.
                config, _ = self.run_repository_setup()
                self.assertFalse(config.getboolean("kavita-stable", "enabled"))
                self.assertTrue(config.getboolean("kavita-nightly", "enabled"))
                for directory in ("repos", "work"):
                    for path in (self.root / directory).glob("*.repo"):
                        path.unlink()

    def test_both_nightly_command_blocks_save_channel_choice_and_use_glob(self):
        html = unescape(packages.instructions("nightly", "1.2.3-1"))
        blocks = [part.split("</code></pre>")[0] for part in html.split("<pre><code>")[1:]]
        self.assertEqual(len(blocks), 2)
        for block in blocks:
            self.assertIn(packages.repository_setup("nightly"), block)
            self.assertIn("--disablerepo='kavita-stable*'", block)
            self.assertLess(block.index("sed -i"), block.index("sudo dnf"))

    @unittest.skipUnless(shutil.which("dnf"), "DNF CLI integration runs in GitHub Actions")
    def test_real_dnf_persistent_selection_and_nightly_only_glob(self):
        _, repos = self.run_repository_setup(existing_stable=True, published=("nightly",))
        command = ["dnf", "--releasever=9", "--noplugins",
                   f"--setopt=reposdir={repos}", f"--setopt=cachedir={self.root / 'cache'}",
                   f"--setopt=persistdir={self.root / 'persist'}",
                   f"--setopt=logdir={self.root / 'logs'}"]
        # With no transaction-level switches, only nightly must be enabled.
        output = subprocess.check_output(command + ["repolist", "--enabled"],
                                         text=True, stderr=subprocess.STDOUT)
        self.assertRegex(output, r"(?m)^kavita-nightly\s")
        self.assertNotRegex(output, r"(?m)^kavita-stable(?:\s|$)")

        (repos / "kavita-stable.repo").unlink()
        output = subprocess.check_output(command + ["--disablerepo=kavita-stable*",
                                         "--enablerepo=kavita-nightly", "repolist", "--enabled"],
                                         text=True, stderr=subprocess.STDOUT)
        self.assertRegex(output, r"(?m)^kavita-nightly\s")
        self.assertNotRegex(output, r"(?m)^kavita-stable(?:\s|$)")

        # Switching to stable must persistently disable previously enabled nightly.
        self.run_repository_setup(existing_nightly=True, selected="stable", published=("stable",))
        output = subprocess.check_output(command + ["repolist", "--enabled"],
                                         text=True, stderr=subprocess.STDOUT)
        self.assertRegex(output, r"(?m)^kavita-stable\s")
        self.assertNotRegex(output, r"(?m)^kavita-nightly(?:\s|$)")

    def test_nightly_only_publication_does_not_require_stable_download(self):
        config, _ = self.run_repository_setup(existing_stable=True, published=("nightly",))
        self.assertTrue(config.getboolean("kavita-nightly", "enabled"))
        self.assertFalse(config.getboolean("kavita-stable", "enabled"))
        self.assertNotIn("curl -fsSLo kavita-stable.repo", packages.repository_setup("nightly"))

    def test_stable_only_publication_disables_existing_enabled_nightly(self):
        config, _ = self.run_repository_setup(existing_nightly=True, selected="stable",
                                             published=("stable",))
        self.assertTrue(config.getboolean("kavita-stable", "enabled"))
        self.assertFalse(config.getboolean("kavita-nightly", "enabled"))
        for channel in ("stable", "nightly"):
            for option in ("gpgcheck", "repo_gpgcheck", "sslverify"):
                self.assertTrue(config.getboolean(f"kavita-{channel}", option))
        html = unescape(packages.instructions("stable", "1.2.3-1"))
        self.assertIn(packages.repository_setup("stable"), html)
        self.assertIn("--disablerepo='kavita-nightly*' --enablerepo=kavita-stable install kavita", html)
        self.assertNotIn("curl -fsSLo kavita-nightly.repo", html)


if __name__ == "__main__":
    unittest.main()
