"""Run with python -m unittest -v from the project directory."""

import unittest

from sentinel import Monitor


class FreshnessTests(unittest.TestCase):
    def setUp(self):
        self.node = Monitor(timeout=90)
        self.node.observe(0, "online")

    def test_online_alone_times_out(self):
        self.node.observe(89, "tick")
        self.assertEqual(self.node.state, "WAITING")
        self.node.observe(90, "tick")
        self.assertEqual(self.node.state, "STALE")

    def test_duplicate_online_does_not_extend_deadline(self):
        self.node.observe(1, "sample", 1, 20)
        self.node.observe(85, "online")
        self.node.observe(92, "tick")
        self.assertEqual(self.node.history[-1].at, 91)

    def test_equal_values_with_new_timestamps_are_fresh(self):
        for t in (1, 61, 121, 181):
            self.assertTrue(self.node.observe(t, "sample", t, 18))
        self.assertEqual(self.node.deadline, 271)
        self.assertEqual(len(self.node.history), 2)

    def test_delayed_delivery_expires_from_measurement(self):
        self.node.observe(65, "sample", 10, 23)
        self.node.observe(120, "tick")
        self.assertEqual(self.node.history[-1].at, 100)

    def test_timeout_precedes_sample_at_boundary(self):
        self.node.observe(1, "sample", 1, 20)
        self.node.observe(91, "sample", 91, 21)
        self.assertEqual([(c.at, c.state) for c in self.node.history[-2:]],
                         [(91, "STALE"), (91, "FRESH")])

    def test_old_or_duplicate_sample_does_not_extend_deadline(self):
        self.node.observe(30, "sample", 30, 4)
        for t in (15, 30):
            self.assertFalse(self.node.observe(80, "sample", t, 7))
        self.assertEqual(self.node.deadline, 120)

    def test_expired_first_sample_cannot_clear_stale(self):
        self.assertFalse(self.node.observe(120, "sample", 30, 4))
        self.assertEqual(self.node.state, "STALE")

    def test_disconnect_cancels_pending_timeout(self):
        self.node.observe(1, "sample", 1, 20)
        self.node.observe(3, "offline")
        self.assertFalse(self.node.observe(5, "sample", 4, 23))
        self.node.observe(130, "tick")
        self.assertEqual(self.node.state, "OFFLINE")

    def test_reconnect_requires_new_observation(self):
        self.node.observe(2, "offline")
        self.node.observe(12, "online")
        self.assertFalse(self.node.observe(13, "sample", 10, 20))
        self.assertEqual(self.node.state, "WAITING")
        self.node.observe(15, "sample", 14, 19)
        self.assertEqual(self.node.state, "FRESH")

    def test_one_alert_per_silent_period(self):
        for t in (91, 100, 180):
            self.node.observe(t, "tick")
        self.assertEqual(len(self.node.history), 2)
        self.node.observe(181, "sample", 181, 4)
        self.node.observe(300, "tick")
        self.assertEqual([c.at for c in self.node.history if c.state == "STALE"],
                         [90, 271])

    def test_rejections_preserve_original_sample_times_and_reasons(self):
        self.node.observe(10, "sample", 10, 22)
        self.node.observe(15, "sample", 8, 21)
        self.node.observe(16, "sample", 10, 22)
        self.node.observe(110, "sample", 20, 23)
        self.node.observe(111, "offline")
        self.node.observe(112, "sample", 112, 24)
        self.node.observe(120, "online")
        self.node.observe(121, "sample", 10, 22)
        self.assertEqual([(r.received, r.sampled, r.reason) for r in self.node.rejections], [
            (15, 8, "out of order"),
            (16, 10, "duplicate timestamp"),
            (110, 20, "expired on arrival"),
            (112, 112, "no active session"),
            (121, 10, "predates current session"),
        ])
        self.assertEqual(self.node.state, "WAITING")
        self.assertEqual(self.node.deadline, 210)

    def test_bad_sample_is_rejected_before_state_change(self):
        for stamp, temp in [(20, float("inf")), (1, float("nan")), (101, 19), (-1, 0)]:
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                self.node.observe(100, "sample", stamp, temp)
        self.assertEqual(self.node.now, 0)
        self.assertEqual(self.node.state, "WAITING")

    def test_rejects_backward_time(self):
        self.node.observe(4, "tick")
        with self.assertRaises(ValueError):
            self.node.observe(3, "offline")

    def test_bad_timeout(self):
        with self.assertRaises(ValueError):
            Monitor(0)
