import unittest

import numpy as np

from tools.frida_runtime_probe import material_shared_audio_v636 as group


def track(first=0, length=3200, **changes):
    return dict(dict(event="e", request="A", first=first, length=length, bus="VOICE"),**changes)


class IntervalComparison(unittest.TestCase):
    def test_partial_frame_and_exact_next_boundary(self):
        a = np.ones((1601,2))
        t = track(1600, 1601)
        self.assertIsNone(group.slice_at(t,a,0,1600))
        left, part = group.slice_at(t,a,3200,1600)
        self.assertEqual((left,len(part)), (0,1))
        left, part = group.slice_at(t,a,1500,1600)
        self.assertEqual((left,len(part)), (100,1500))

    def test_undated_is_not_zero(self):
        silent = np.zeros((3200,2))
        with self.assertRaises(ValueError):
            group.slice_at(track(""),silent,0,1600)
        with self.assertRaises(ValueError):
            group.slice_at(track(0),silent[:200],0,1600)
        self.assertIsNotNone(group.slice_at(track(0),silent,0,1600))

    def test_silent_portion_with_active_requests_is_not_two_empty_slots(self):
        a = dict(event="e",first="0",source_frames="2",identity="A")
        b = dict(event="f",first="0",source_frames="2",identity="B")
        z = np.zeros((1600,2))
        result = group.compare([(a,b,"hash")],
            [track(length=1600),track(length=1600,event="f",request="B")],{("e","A"):z,("f","B"):z})
        self.assertFalse(result[0]["same_request_intervals"])
        self.assertFalse(result[0]["active_b"])
        self.assertFalse(result[0]["both_clear"])
        self.assertTrue(result[1]["both_clear"])
        self.assertFalse(any(x["delete_frame"] for x in result))

    def test_same_event_and_request_at_different_phases(self):
        f = np.arange(6400).reshape(3200,2)
        def signature(n):
            return group.signature([track()],{("e","A"):f},"e",n)
        self.assertNotEqual(signature(0),signature(1))
        self.assertEqual(signature(2),[])

    def test_exact_owner_required(self):
        values = [track(),track(event="g")]
        with self.assertRaises(ValueError):
            group.one(values,request="A")
        with self.assertRaises(ValueError):
            group.one(values,event="unknown")
        self.assertEqual(group.one(values,event="g",request="A"), values[1])
