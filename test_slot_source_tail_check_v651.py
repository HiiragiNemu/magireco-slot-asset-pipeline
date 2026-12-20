import unittest

import numpy as np

from tools.frida_runtime_probe import slot_source_tail_check_v651 as a


class TestTailEvidence(unittest.TestCase):
    def test_padded_rms_not_last_peak(self):
        v=np.zeros((3201,2))
        v[:1600,0]=.01
        v[2000,1]=.1
        self.assertEqual(a.end42(v),1)
        v[-1,0]=.5
        self.assertEqual(a.end42(v),3)
        v[:]=0
        self.assertEqual(a.end42(v),0)

    def test_window_restarts_at_boundary(self):
        v=np.zeros((984,2))
        v[17:497]=.1
        x=a.measure(v,17)
        self.assertEqual((x["windows"],x["over36"],x["partial"]),(2,1,7))
        for bad in (-1,984):
            with self.assertRaises(ValueError):
                a.measure(v,bad)

    def test_missing_later_visit_and_out_of_sync(self):
        x=dict(kind="23",routes="28:4",event="ac0504_015",key="a")
        y=dict(selector_visits="23:28:4",event=x["event"],event_key="a")
        self.assertFalse(a.route_positions([x],[y])[0]["runtime_exit_known"])
        with self.assertRaises(ValueError):
            a.route_positions([x],[dict(y,event_key="b")])
        with self.assertRaises(ValueError):
            a.route_positions([x,dict(x,routes="28:5",event="after")],
                              [y,dict(y,selector_visits="23:28:5",event="after")])

    def test_equal_scale(self):
        a1=np.ones((40,2))
        a2=np.ones((288040,2))*.5
        self.assertEqual(a.compare(a1,a2,288000,288040),6.021)
        with self.assertRaises(ValueError):
            a.compare(a1,a2,288000,288041)
