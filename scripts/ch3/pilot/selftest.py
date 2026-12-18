"""CPU checks for pilot plans and visible structures. No source volumes."""
import unittest
import numpy as np

from src.data import build_proxy, field_spec, plan_proxy, verify_proxy, load_scene_config
from src.render import Camera
from .plan import DEFAULT_TF, SCENES, digest, manifest
from .quality import visible_quality


class PilotTests(unittest.TestCase):
    def test_s0(self):
        plan = manifest("S0")
        self.assertEqual(plan["asset_id"], "D3")
        self.assertEqual({e["fault"] for e in plan["inputs"]},
                         {None, "proxy_only", "wrong_scene", "stale", "missing"})
        for e in plan["inputs"]:
            self.assertEqual(e["scene"]["transfer_function_id"], DEFAULT_TF)
            Camera(**e["scene"]["camera"]).basis()

    def test_pairs(self):
        self.assertEqual(len(load_scene_config(SCENES)), 6)
        plan = manifest("S1")
        self.assertEqual(digest(plan), digest(manifest("S1")))
        self.assertEqual(len(plan["blocks"]), 6)
        self.assertEqual(len({r["run_id"] for b in plan["blocks"] for r in b["runs"]}), 12)
        for i, block in enumerate(plan["blocks"]):
            self.assertEqual(block["calibration_status"], "uncalibrated")
            self.assertEqual(block["runs"][0]["method"], ("B3-0", "B3-2")[i % 2])
            self.assertEqual({r["method"] for r in block["runs"]}, {"B3-0", "B3-2"})
            rows = block["inputs"]
            self.assertEqual({r["input_sha256"] for r in block["runs"]}, {digest(rows)})
            self.assertEqual(rows[-1]["phase"], "static")
            self.assertGreater(block["static_until_ms"], rows[-1]["offset_ms"])
            self.assertTrue(all(x["offset_ms"] < y["offset_ms"] for x, y in zip(rows, rows[1:])))
            changes = [c for e in rows for c in e["changes"]]
            if block["trajectory"] == "A3":
                self.assertEqual(changes, ["view_jump", "opacity_transfer_change"])
                self.assertNotEqual(rows[0]["scene"]["transfer_function_id"],
                                    rows[-1]["scene"]["transfer_function_id"])
                self.assertEqual(block["scene_origin"], "pilot_variant")
            else:
                self.assertFalse(changes)

    def test_thin_loss(self):
        field = field_spec("D4", "labels")
        src = np.zeros((1, 4, 6), dtype=np.int32)
        src[:, 1, :] = 5
        spec = plan_proxy(src.shape, (1, 2, 2), field, "fixture", "D4")
        proxy = build_proxy(src, spec)
        self.assertTrue(verify_proxy(src, proxy, spec)["no_new_category"])
        mapped = np.empty_like(src)
        for idx in np.ndindex(proxy.shape):
            mapped[spec.source_slab(idx)] = proxy[idx]
        visible = np.ones_like(src[0], dtype=bool)
        visible[:, -1] = False
        report = visible_quality(src[0], mapped[0], visible, field, thin=src[0] == 5)
        self.assertEqual(report["thin"], {"support": 5, "recall": 0.0})
        self.assertEqual(report["classes"]["5"], report["thin"])
        self.assertEqual(report["reference_edges"], 10)
        self.assertEqual(report["exact_edge_f1"], 0)
        self.assertEqual(visible_quality(src[0], src[0], visible, field)["exact_edge_f1"], 1)

    def test_masks_and_alignment(self):
        field = field_spec("D4", "labels")
        ref = np.ma.array([[0, 5, 1, 1]], mask=[[False, True, False, False]])
        other = np.array([[0, 1, np.nan, 9]])
        visible = np.array([[True, True, True, False]])
        report = visible_quality(ref, other, visible, field)
        self.assertEqual(report["visible"], {"support": 2, "recall": 0.5})
        self.assertEqual(report["missing"], 1)
        self.assertIsNone(report["exact_edge_f1"])
        with self.assertRaises(ValueError):
            visible_quality(ref, other.T, visible, field)
        with self.assertRaises(ValueError):
            visible_quality(ref, other, ~visible, field)
        shifted = np.array([[1, 0, 0, 1]])
        self.assertLess(visible_quality(shifted, np.roll(shifted, 1), ~np.zeros_like(visible),
                                        field)["exact_edge_f1"], 1)


if __name__ == "__main__":
    unittest.main()
