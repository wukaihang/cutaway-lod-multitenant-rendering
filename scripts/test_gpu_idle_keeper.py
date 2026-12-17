"""Focused checks for GPU holder start and stop behavior (no GPU required)."""

import unittest
from unittest.mock import patch

import gpu_idle_keeper as keeper


class FakeProcess:
    pid = 1234

    def poll(self):
        return None


class GpuIdleKeeperTests(unittest.TestCase):
    def setUp(self):
        self.monitor = keeper.GpuIdleKeeper(
            gpu_indices=(0,),
            min_fraction=0.60,
            max_fraction=0.80,
            min_utilization_percent=40,
            max_utilization_percent=70,
            interval_seconds=10,
            idle_samples=2,
            idle_memory_fraction=0.10,
            idle_utilization_percent=5,
        )
        self.idle_snapshot = keeper.GpuSnapshot(0, "gpu-0", 1000, 0, 0)

    def test_existing_holder_stays_running_when_another_process_appears(self):
        self.monitor.holders[0] = FakeProcess()
        with (
            patch.object(keeper, "read_gpu_snapshots", return_value={0: self.idle_snapshot}),
            patch.object(keeper, "read_compute_pids", return_value={"gpu-0": {1234, 5678}}),
            patch.object(self.monitor, "stop_holder") as stop_holder,
        ):
            self.monitor.sample()
        stop_holder.assert_not_called()
        self.assertIn(0, self.monitor.holders)

    def test_holder_starts_only_after_two_idle_samples(self):
        with (
            patch.object(keeper, "read_gpu_snapshots", return_value={0: self.idle_snapshot}),
            patch.object(keeper, "read_compute_pids", return_value={}),
            patch.object(self.monitor, "start_holder") as start_holder,
        ):
            self.monitor.sample()
            start_holder.assert_not_called()
            self.monitor.sample()
            start_holder.assert_called_once_with(0)

    def test_start_holder_passes_random_ranges(self):
        with patch.object(
            keeper.subprocess, "Popen", return_value=FakeProcess()
        ) as popen:
            self.monitor.start_holder(0)
        command = popen.call_args.args[0]
        self.assertEqual(
            command[command.index("--min-fraction") + 1],
            "0.6",
        )
        self.assertEqual(command[command.index("--max-fraction") + 1], "0.8")
        self.assertEqual(command[command.index("--min-utilization") + 1], "40")
        self.assertEqual(command[command.index("--max-utilization") + 1], "70")

    def test_default_ranges_and_legacy_targets(self):
        parser = keeper.build_parser()
        args = parser.parse_args(["hold", "--gpu", "0"])
        keeper.resolve_ranges(parser, args)
        self.assertEqual((args.min_fraction, args.max_fraction), (0.60, 0.80))
        self.assertEqual((args.min_utilization, args.max_utilization), (40, 70))

        legacy = parser.parse_args(
            ["hold", "--gpu", "0", "--target-fraction", "0.9", "--target-utilization", "80"]
        )
        keeper.resolve_ranges(parser, legacy)
        self.assertEqual((legacy.min_fraction, legacy.max_fraction), (0.9, 0.9))
        self.assertEqual((legacy.min_utilization, legacy.max_utilization), (80, 80))


if __name__ == "__main__":
    unittest.main()
