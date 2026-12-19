"""v0.2.0: reel-node node/staging.txt and node/stable.txt pin a real release."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROMOTE = ROOT / "scripts" / "promote.py"
NODE_CH = ROOT / "products" / "reel-node" / "channels" / "node"
NODE_REL = ROOT / "products" / "reel-node" / "releases" / "node"
ID_RE = re.compile(r"^[0-9A-Za-z._:\-]+$")


def channel_release(path: Path) -> str:
    if not path.is_file():
        raise AssertionError(f"missing channel pointer {path.relative_to(ROOT)}")
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if not ID_RE.match(line):
            raise AssertionError(f"invalid release id in {path}: {line!r}")
        return line
    raise AssertionError(f"no release id in {path}")


class NodeChannelTest(unittest.TestCase):
    def test_node_has_dev_staging_stable_pins(self) -> None:
        for channel in ("dev", "staging", "stable"):
            rid = channel_release(NODE_CH / f"{channel}.txt")
            rel = NODE_REL / rid
            self.assertTrue(
                (rel / "release.json").is_file(),
                f"{channel} points at {rid} with no release.json",
            )
            meta = json.loads((rel / "release.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["product"], "reel-node")
            self.assertEqual(meta["variant"], "node")
            self.assertEqual(meta["release"], rid)
            self.assertTrue(
                (rel / "manifest.arm64.env").is_file(),
                f"{channel} release {rid} has no arm64 manifest",
            )

    def test_promote_node_dev_to_staging_then_stable(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        product = tmp / "products" / "reel-node"
        shutil.copytree(ROOT / "products" / "reel-node" / "releases" / "node", product / "releases" / "node")
        (product / "channels" / "node").mkdir(parents=True)
        shutil.copy(NODE_CH / "dev.txt", product / "channels" / "node" / "dev.txt")
        rid = channel_release(product / "channels" / "node" / "dev.txt")

        def promote(to_channel: str, from_channel: str) -> str:
            res = subprocess.run(
                [
                    sys.executable,
                    str(PROMOTE),
                    "--catalog-root",
                    str(tmp),
                    "--product",
                    "reel-node",
                    "--variant",
                    "node",
                    "--from-channel",
                    from_channel,
                    "--to-channel",
                    to_channel,
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            return res.stdout.strip()

        self.assertEqual(promote("staging", "dev"), rid)
        self.assertEqual(channel_release(product / "channels" / "node" / "staging.txt"), rid)
        self.assertEqual(promote("stable", "staging"), rid)
        self.assertEqual(channel_release(product / "channels" / "node" / "stable.txt"), rid)


if __name__ == "__main__":
    unittest.main()
