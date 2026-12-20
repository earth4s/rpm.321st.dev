"""Regression tests for the metadata signature acceptance policy."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("packages", Path(__file__).with_name("packages.py"))
packages = importlib.util.module_from_spec(spec)
spec.loader.exec_module(packages)

SIGNER = "A" * 40
PRIMARY = "B" * 40
VALID = f"[GNUPG:] VALIDSIG {SIGNER} 2026-01-01 1767225600 0 4 0 22 8 00 {PRIMARY}\n"
GOOD = f"[GNUPG:] GOODSIG {SIGNER[-16:]} Test key\n"


class SignaturePolicyTests(unittest.TestCase):
    def verify(self, status):
        with patch.object(packages.subprocess, "check_output", return_value=status):
            packages.verify_metadata(Path("repomd.xml"), "/unused", SIGNER, PRIMARY)

    def test_current_signature_is_accepted(self):
        self.verify(GOOD + VALID)

    def test_failure_status_overrides_validsig(self):
        for status in ("EXPKEYSIG", "REVKEYSIG", "EXPSIG", "BADSIG", "ERRSIG",
                       "KEYREVOKED", "NO_PUBKEY", "NODATA", "FAILURE", "ERROR"):
            for output in (f"[GNUPG:] {status} detail\n" + GOOD + VALID,
                           GOOD + VALID + f"[GNUPG:] {status} detail\n"):
                with self.subTest(status=status, output=output):
                    with self.assertRaisesRegex(ValueError, status):
                        self.verify(output)

    def test_validsig_without_goodsig_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "good signature"):
            self.verify(VALID)

    def test_wrong_signer_or_primary_is_rejected(self):
        for output in (VALID.replace(SIGNER, "C" * 40), VALID.replace(PRIMARY, "D" * 40)):
            with self.subTest(output=output):
                with self.assertRaisesRegex(ValueError, "Unexpected signer"):
                    self.verify(GOOD + output)

    def test_missing_or_multiple_signatures_are_rejected(self):
        for output in ("", GOOD, GOOD + VALID + VALID, GOOD + GOOD + VALID):
            with self.subTest(output=output):
                with self.assertRaises(ValueError):
                    self.verify(output)

    def test_unused_expired_subkey_does_not_reject_current_signer(self):
        # GnuPG documents KEYEXPIRED as applying to unused subkeys too.
        self.verify("[GNUPG:] KEYEXPIRED 1000000000\n" + GOOD + VALID)

    def test_gpg_nonzero_exit_is_rejected(self):
        with patch.object(packages.subprocess, "check_output",
                          side_effect=subprocess.CalledProcessError(1, ["gpg"])):
            with self.assertRaises(subprocess.CalledProcessError):
                packages.verify_metadata(Path("repomd.xml"), "/unused", SIGNER, PRIMARY)


class GpgIntegrationTests(unittest.TestCase):
    def test_expired_signing_subkey_with_zero_exit_is_rejected(self):
        with tempfile.TemporaryDirectory() as home:
            def gpg(*args, historical=False):
                command = ["gpg", "--homedir", home, "--batch", "--yes",
                           "--pinentry-mode", "loopback", "--passphrase", ""]
                if historical:
                    command += ["--faked-system-time", str(int(time.time()) - 172800)]
                return subprocess.check_output(command + list(args), text=True,
                                               stderr=subprocess.PIPE)

            gpg("--quick-generate-key", "Metadata test <metadata@example.invalid>",
                "ed25519", "cert", "0", historical=True)
            primary = next(line.split(":")[9] for line in
                           gpg("--with-colons", "--list-keys").splitlines()
                           if line.startswith("fpr:"))
            gpg("--quick-add-key", primary, "ed25519", "sign", "1d", historical=True)
            signer = [line.split(":")[9] for line in
                      gpg("--with-colons", "--list-keys").splitlines()
                      if line.startswith("fpr:")][-1]
            xml = Path(home) / "repomd.xml"
            xml.write_text("<repomd/>")
            gpg("--local-user", signer + "!", "--armor", "--detach-sign", str(xml),
                historical=True)
            gpg("--output", str(Path(home) / "public.gpg"), "--export", primary)
            # check_output also proves GPG returned zero in this case.
            status = gpg("--no-default-keyring", "--keyring", str(Path(home) / "public.gpg"),
                         "--status-fd", "1", "--verify", str(xml) + ".asc", str(xml))
            self.assertIn("[GNUPG:] EXPKEYSIG ", status)
            self.assertIn("[GNUPG:] VALIDSIG ", status)
            with self.assertRaisesRegex(ValueError, "EXPKEYSIG"):
                packages.verify_metadata(xml, home, signer, primary)


if __name__ == "__main__":
    unittest.main()
