"""publish.py: single-publisher releases and key-owned multi-publisher assembly."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLISH = ROOT / "scripts" / "publish.py"
NODE_KEYS = ROOT / "products" / "reel-node" / "keys" / "node.json"


def digest(ch: str) -> str:
    return "sha256:" + ch * 64


BESU = f"BESU_IMAGE=ghcr.io/reelcommerce/reel-node/besu@{digest('a')}"
POSTGRES = f"POSTGRES_IMAGE=ghcr.io/reelcommerce/reel-docker/postgres@{digest('b')}"
SERVER = f"PREFECT_SERVER_IMAGE=ghcr.io/reelcommerce/reel-docker/prefect-server@{digest('c')}"
WORKER = f"PREFECT_WORKER_IMAGE=ghcr.io/reelcommerce/reel-docker/prefect-worker@{digest('d')}"
WORKER2 = f"PREFECT_WORKER_IMAGE=ghcr.io/reelcommerce/reel-docker/prefect-worker@{digest('e')}"
BESU2 = f"BESU_IMAGE=ghcr.io/reelcommerce/reel-node/besu@{digest('f')}"


class PublishTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        keys = self.tmp / "products" / "reel-node" / "keys"
        keys.mkdir(parents=True)
        shutil.copy(NODE_KEYS, keys / "node.json")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp)

    def publish(self, product: str, variant: str, source: str, rid: str, *pins: str, ok: bool = True):
        manifest = self.tmp / f"in-{rid}.env"
        manifest.write_text("# test\n" + "\n".join(pins) + "\n", encoding="utf-8")
        cmd = [
            sys.executable, str(PUBLISH), "--catalog-root", str(self.tmp),
            "--product", product, "--variant", variant, "--channel", "dev",
            "--arch", f"arm64={manifest}", "--release-id", rid,
        ]
        if source:
            cmd += ["--source-repo", source, "--source-sha", "abc"]
        res = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(res.returncode == 0, ok, res.stderr)
        return res

    def manifest(self, product: str, variant: str, rid: str) -> dict[str, str]:
        text = (self.tmp / "products" / product / "releases" / variant / rid / "manifest.arm64.env").read_text()
        return dict(ln.split("=", 1) for ln in text.splitlines() if ln and not ln.startswith("#"))

    def release(self, rid: str) -> dict:
        return json.loads((self.tmp / "products/reel-node/releases/node" / rid / "release.json").read_text())

    def channel(self) -> str:
        return (self.tmp / "products/reel-node/channels/node/dev.txt").read_text().strip()

    def test_single_publisher_variant_unchanged(self) -> None:
        self.publish("reel-builder", "builder", "", "r1", "BUILDER_IMAGE=x/y@" + digest("1"))
        rel = json.loads((self.tmp / "products/reel-builder/releases/builder/r1/release.json").read_text())
        self.assertNotIn("assembly", rel)

    def test_publishers_carry_each_others_keys(self) -> None:
        res = self.publish("reel-node", "node", "reelcommerce/reel-docker", "r1", POSTGRES, SERVER, WORKER)
        self.assertIn("missing BESU_IMAGE", res.stderr)
        self.publish("reel-node", "node", "reelcommerce/reel-chain", "r2", BESU)
        pins = self.manifest("reel-node", "node", "r2")
        self.assertEqual(set(pins), {"BESU_IMAGE", "POSTGRES_IMAGE", "PREFECT_SERVER_IMAGE", "PREFECT_WORKER_IMAGE"})
        self.assertEqual(self.release("r2")["assembly"], {
            "baseline": "r1",
            "architectures": {"arm64": {
                "published": ["BESU_IMAGE"],
                "carried": ["POSTGRES_IMAGE", "PREFECT_SERVER_IMAGE", "PREFECT_WORKER_IMAGE"],
            }},
        })

        self.publish("reel-node", "node", "reelcommerce/reel-docker", "r3", POSTGRES, SERVER, WORKER2)
        pins = self.manifest("reel-node", "node", "r3")
        self.assertEqual(pins["BESU_IMAGE"], BESU.split("=", 1)[1])
        self.assertEqual(pins["PREFECT_WORKER_IMAGE"], WORKER2.split("=", 1)[1])

        self.publish("reel-node", "node", "reelcommerce/reel-chain", "r4", BESU2)
        pins = self.manifest("reel-node", "node", "r4")
        self.assertEqual(pins["BESU_IMAGE"], BESU2.split("=", 1)[1])
        self.assertEqual(pins["PREFECT_WORKER_IMAGE"], WORKER2.split("=", 1)[1])
        self.assertEqual(self.channel(), "r4")
        self.assertEqual(self.manifest("reel-node", "node", "r2")["BESU_IMAGE"], BESU.split("=", 1)[1])

    def test_publisher_cannot_send_foreign_key(self) -> None:
        res = self.publish("reel-node", "node", "reelcommerce/reel-docker", "r1", POSTGRES, BESU, ok=False)
        self.assertIn("BESU_IMAGE is owned by reelcommerce/reel-chain", res.stderr)
        res = self.publish("reel-node", "node", "reelcommerce/reel-chain", "r1", BESU, POSTGRES, ok=False)
        self.assertIn("POSTGRES_IMAGE is owned by reelcommerce/reel-docker", res.stderr)

    def test_undeclared_key_and_missing_source_refused(self) -> None:
        res = self.publish(
            "reel-node", "node", "reelcommerce/reel-docker", "r1",
            "REDIS_IMAGE=x/redis@" + digest("2"), ok=False,
        )
        self.assertIn("REDIS_IMAGE is not a declared key", res.stderr)
        res = self.publish("reel-node", "node", "", "r1", BESU, ok=False)
        self.assertIn("--source-repo is required", res.stderr)

    def test_source_repo_case_insensitive(self) -> None:
        self.publish("reel-node", "node", "ReelCommerce/reel-chain", "r1", BESU)


if __name__ == "__main__":
    unittest.main()
