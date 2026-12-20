"""CPU checks for moving vertical sections."""
import unittest

import numpy as np

from scripts.section_replay import cost


class SectionTests(unittest.TestCase):
    def test_cost(self):
        count = np.array([[8, 2], [12, 4], [100, 0]])
        self.assertEqual(cost(count, np.array([1, 0, -1])), (14, 20))
        with self.assertRaises(ValueError):
            cost(count, np.array([1, 0, 1]))
