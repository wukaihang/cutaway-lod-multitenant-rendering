"""Cooperative mode tests use private lock files and mock GPU processes."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from scripts import gpu1


class MonitorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(gpu1, "LOCKS", Path(tmp.name)))
        self.enterContext(patch.object(gpu1, "status", return_value=(18, 0)))
        self.monitor = gpu1.Monitor()
        self.addCleanup(self.monitor.request.close)
        self.addCleanup(self.monitor.reservation.close)

    def test_graphics_is_busy(self):
        with patch.object(gpu1, "smi", return_value="1 9 G 4 0 Xorg\n1 24 G 90 0 python\n"):
            self.assertEqual(gpu1.workloads(), {24})
            with patch.object(self.monitor, "start_holder") as start:
                self.monitor.sample()
                self.monitor.sample()
                start.assert_not_called()

    def test_request_stops_holder_then_rearms(self):
        holder = Mock(pid=40)
        holder.poll.return_value = None
        self.monitor.holders[1] = holder
        self.assertTrue(gpu1.try_lock(self.monitor.reservation))
        with gpu1.lockfile("request") as request, gpu1.lockfile("reservation") as released:
            self.assertTrue(gpu1.try_lock(request))
            self.assertFalse(gpu1.try_lock(released))
            self.monitor.sample()
            holder.terminate.assert_called_once()
            holder.wait.assert_called_once()
            self.assertTrue(gpu1.try_lock(released))
            self.monitor.sample()
            self.assertFalse(self.monitor.holders)
        with patch.object(gpu1, "workloads", return_value=set()), patch.object(
            self.monitor, "start_holder"
        ) as start:
            self.monitor.sample()
            start.assert_not_called()
            self.monitor.sample()
            start.assert_called_once_with(1)

    def test_other_job_does_not_get_signalled(self):
        holder = Mock(pid=40)
        holder.poll.return_value = None
        self.monitor.holders[1] = holder
        with patch.object(gpu1, "workloads", return_value={40, 101}):
            self.monitor.sample()
        holder.terminate.assert_called_once()
        self.assertFalse(self.monitor.holders)
