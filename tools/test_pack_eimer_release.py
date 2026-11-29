import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import pack_eimer_release as handoff


class OfflineHandoffTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.apk = self.root / "candidate.apk"
        self.commit = "a" * 40
        with ZipFile(self.apk, "w") as apk:
            apk.writestr("META-INF/version-control-info.textproto", f'  revision: "{self.commit}"\n')
        self.digest = handoff.signer.fingerprint(self.apk)
        self.output = self.root / "kit.zip"

    def test_reproducible_allowlist_and_signing_command(self):
        (self.root / handoff.signer.KEYSTORE).write_bytes(b"private input fixture")
        (self.root / handoff.signer.LIBRARY_PASSWORD).write_text("private input fixture")
        manifest = b"package: name='de.zimt.eimerliste' versionCode='60'"
        with patch.object(handoff.signer, "run", return_value=manifest):
            digest = handoff.pack(self.apk, self.output, self.commit, 123, self.digest)
            again = self.root / "second.zip"
            self.assertEqual(handoff.pack(self.apk, again, self.commit, 123, self.digest), digest)
            with self.assertRaises(FileExistsError):
                handoff.pack(self.apk, self.output, self.commit, 123, self.digest)
        with ZipFile(self.output) as bundle:
            self.assertEqual(bundle.namelist(), ["kandidat.bin", "eimer_signer.py", "SIGNIEREN.txt"])
            self.assertEqual(bundle.read("kandidat.bin"), self.apk.read_bytes())
            self.assertEqual(bundle.read("eimer_signer.py"), Path(handoff.signer.__file__).read_bytes())
            guide = bundle.read("SIGNIEREN.txt").decode()
            self.assertIn(f"--sha256 {self.digest}", guide)
            self.assertIn("Eimer-Liste-60-UPDATE.apk", guide)
            self.assertIn(f"{handoff.REPO}/actions/runs/123", guide)

    def test_wrong_hash_commit_or_package_prevent_publication(self):
        with self.assertRaisesRegex(ValueError, "APK-Hash"):
            handoff.pack(self.apk, self.output, self.commit, 123, "0" * 64)
        with self.assertRaisesRegex(ValueError, "eingebettete Git-Commit"):
            handoff.pack(self.apk, self.output, "b" * 40, 123, self.digest)
        with patch.object(handoff.signer, "run", return_value=b"package: name='example.debug' versionCode='60'"):
            with self.assertRaisesRegex(ValueError, "Manifest"):
                handoff.pack(self.apk, self.output, self.commit, 123, self.digest)
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
