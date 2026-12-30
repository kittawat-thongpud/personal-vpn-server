from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import publish
import release_policy


class ReleaseBoundary(unittest.TestCase):
    def test_release_candidate_upgrade_order(self):
        versions = ["1.0.3", "1.0.4-dev.90", "1.0.4-rc.1", "1.0.4-rc.9", "1.0.4",
                    "1.0.5-rc.1", "1.0.5", "1.0.6", "1.0.7-rc.1", "1.0.7-rc.2", "1.0.7"]
        self.assertEqual([publish.version_code(v) for v in versions],
                         [1000300, 1000390, 1000391, 1000399, 1000400, 1000491, 1000500, 1000600, 1000691, 1000692, 1000700])
        for v in ("1.0.3-rc.1", "1.0.4-rc.0", "1.0.4-rc.01", "1.0.4-rc.10", "1.0.4-dev.91"):
            with self.assertRaises(ValueError):
                publish.version_code(v)

    def test_order(self):
        self.assertEqual([publish.version_code(v) for v in ("0.9.8", "1.0.0-dev.1",
            "1.0.0-dev.2", "1.0.0-dev.99", "1.0.0")], [90800,999901,999902,999999,1000000])
        for v in ("1.0.0-dev.0","1.0.0-dev.100","1.0.0-","01.0.0","1.0.0-dev.01"):
            with self.assertRaises(ValueError):
                publish.version_code(v)
        paths = ["spec/contracts.json", "scripts/gen_spec.py", "core/wrapper.go"]
        self.assertEqual(paths, release_policy.runtime_changes(paths))

    def test_strict_directory(self):
        for extra in (".private", "notes.txt", "folder", "symlink", "duplicate"):
            with self.subTest(extra=extra), TemporaryDirectory() as d:
                root = Path(d)
                files = publish.required_assets("1.0.0")
                for name in files:
                    (root/name).write_bytes(b"test")
                for arch in ("android", "x86", "x64"):
                    (root/f"SHA256SUMS-{arch}.txt").write_text("".join(
                        f"{publish.digest(root/name)}  {name}\n" for name in files
                        if arch in name.lower()))
                publish.verify_bundle(root, "1.0.0")
                if extra == "folder":
                    (root/extra).mkdir()
                elif extra == "symlink":
                    try:
                        (root/extra).symlink_to("ANDROID-SIGNATURE.txt")
                    except OSError:
                        continue  # Linux repeats this check with symlink privileges.
                elif extra == "duplicate":
                    p = root/"SHA256SUMS-x86.txt"
                    p.write_text(p.read_text()*2)
                else:
                    (root/extra).touch()
                with self.assertRaises(ValueError):
                    publish.verify_bundle(root, "1.0.0")
