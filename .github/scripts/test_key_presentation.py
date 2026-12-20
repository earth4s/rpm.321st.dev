"""Primary-only presentation with all certificate-validation gates retained."""
import ast
import hashlib
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

from key_presentation import fingerprint_card

PRIMARY = "A" * 40
SIGNER = "B" * 40


class KeyPresentationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        source = Path(__file__).with_name("public_keys.py")
        tree = ast.parse(source.read_text())
        # Load definitions without the script's automatic render at module scope.
        tree.body = [node for node in tree.body if not isinstance(node, ast.With)]
        self.module = types.ModuleType("public_key_presentation_under_test")
        exec(compile(tree, str(source), "exec"), self.module.__dict__)
        for name, filename in (("page", "index.html"), ("active", "RPM-GPG-KEY-321st"),
                               ("primary", "FINGERPRINT"), ("signer", "SIGNING-FINGERPRINT")):
            setattr(self.module, name, self.root / filename)
        self.module.root = self.root
        self.module.folders = (self.root / "staged", self.root / "archive")
        for folder in self.module.folders:
            folder.mkdir()
        self.module.page.write_text("<main><!-- certificate --></main>")
        self.module.active.write_text("unchanged public certificate fixture")
        self.module.primary.write_text(PRIMARY + "\n")
        self.module.signer.write_text(SIGNER + "\n")

    def test_card_has_one_continuous_fingerprint_and_accessible_copy_button(self):
        html = fingerprint_card(PRIMARY, "project-gpg-key")
        self.assertEqual(html.count(PRIMARY), 1)
        self.assertEqual(html.count("<code "), 1)
        self.assertIn("GPG Key Fingerprint", html)
        self.assertIn('data-copy-fingerprint="project-gpg-key"', html)
        self.assertIn('aria-label="Copy GPG key fingerprint"', html)
        self.assertIn('role="status"', html)

    def test_render_hides_internal_details_but_preserves_files_and_rotation_checks(self):
        certificate = b"public rotation fixture"
        staged = self.module.folders[0] / f"{PRIMARY}.asc"
        archived = self.module.folders[1] / f"{PRIMARY}-{hashlib.sha256(certificate).hexdigest()}.asc"
        staged.write_bytes(certificate)
        archived.write_bytes(certificate)
        paths = (self.module.active, self.module.primary, self.module.signer, staged, archived)
        before = {path: path.read_bytes() for path in paths}
        with patch.object(self.module, "public_cert", return_value=[PRIMARY, SIGNER]) as validate:
            self.module.render()
        self.assertEqual({call.args[0] for call in validate.call_args_list},
                         {self.module.active, staged, archived})
        self.assertEqual(before, {path: path.read_bytes() for path in paths})
        html = self.module.page.read_text()
        self.assertIn(PRIMARY, html)
        self.assertNotIn(SIGNER, html)
        self.assertNotIn("SIGNING-FINGERPRINT", html)
        self.assertNotIn("Signing subkey", html)
        self.assertEqual(html.count(" download>"), 1)
        self.assertIn('href="RPM-GPG-KEY-321st"', html)

    def test_hidden_signer_fingerprint_is_still_required_and_checked(self):
        with patch.object(self.module, "public_cert", return_value=[PRIMARY, "C" * 40]):
            with self.assertRaisesRegex(SystemExit, "both fingerprints"):
                self.module.render()

    def test_missing_hidden_fingerprint_file_still_stops_publication(self):
        self.module.signer.unlink()
        with patch.object(self.module, "public_cert", return_value=[PRIMARY, SIGNER]):
            with self.assertRaises(FileNotFoundError):
                self.module.render()

    def test_hidden_archive_filename_checks_still_stop_publication(self):
        (self.module.folders[1] / f'{PRIMARY}-{"0" * 64}.asc').write_text("invalid digest")
        with patch.object(self.module, "public_cert", return_value=[PRIMARY, SIGNER]):
            with self.assertRaisesRegex(SystemExit, "filename mismatch"):
                self.module.render()

    def test_card_escapes_text_and_attribute_values(self):
        html = fingerprint_card("<example>", 'key"id')
        self.assertNotIn("<example>", html)
        self.assertIn("&lt;example&gt;", html)
        self.assertIn("key&quot;id", html)


if __name__ == "__main__":
    unittest.main()
