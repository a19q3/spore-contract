"""Regression tests for atomic build publication."""
from pathlib import Path
from runpy import run_path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


publish = run_path(str(Path(__file__).with_name("publish-contracts.py")))["publish"]


class PublishContractsTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.staged = root / "stage" / "artifacts"
        self.published = root / "build" / "release"
        self.staged.mkdir(parents=True)
        self.published.mkdir(parents=True)
        (self.staged / "spore").write_text("new binary")
        (self.published / "spore").write_text("old binary")

    def test_replaces_managed_files_and_preserves_sidecars(self):
        (self.published / "cluster_agent").write_text("old optional binary")
        (self.published / "checksums").mkdir()
        (self.published / "checksums" / "release.sha256").write_text("sidecar")
        (self.published / "latest.sha256").symlink_to("checksums/release.sha256")

        publish(self.staged, self.published, ["cluster_agent"])

        self.assertEqual((self.published / "spore").read_text(), "new binary")
        self.assertFalse((self.published / "cluster_agent").exists())
        link = self.published / "latest.sha256"
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.read_text(), "sidecar")

    def test_failed_exchange_preserves_previous_profile(self):
        (self.published / "release.sha256").write_text("sidecar")
        with patch.dict(publish.__globals__, exchange=self.fail_exchange):
            with self.assertRaisesRegex(OSError, "exchange failed"):
                publish(self.staged, self.published, [])
        self.assertEqual((self.published / "spore").read_text(), "old binary")
        self.assertEqual((self.published / "release.sha256").read_text(), "sidecar")

    @staticmethod
    def fail_exchange(*_):
        raise OSError("exchange failed")

    @unittest.skipUnless(
        sys.platform.startswith("linux") and shutil.which("cc"),
        "requires a Linux C compiler",
    )
    def test_exchanges_directories_without_a_libc_wrapper(self):
        (self.published / "release.sha256").write_text("sidecar")
        with patch("ctypes.CDLL", return_value=object()):
            publish(self.staged, self.published, [])
        self.assertEqual((self.published / "spore").read_text(), "new binary")
        self.assertEqual((self.published / "release.sha256").read_text(), "sidecar")


if __name__ == "__main__":
    unittest.main()
