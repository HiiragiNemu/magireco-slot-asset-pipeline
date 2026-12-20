from unittest import TestCase
import numpy as np
from tools.frida_runtime_probe import slot_ranch_onset_v654 as a


class TestOnset(TestCase):
    def setUp(self):
        self.body=b"x\r\n\r\n"*28+b"29\r\n00:01:33,734 --> 00:01:35,841\r\nX\r\n"
        self.clock=[(i*1000,i*1000+500)for i in range(28)]+[(93734,95841)]
        self.proposal=dict(page="29",event="ac1102_014",request="4044",applied="False",audio_sample="4499200",
                           proposed_ms="93733",keep_end_ms="95841")

    def test_exact_delta(self):
        result=a.corrected(self.body,self.clock,self.proposal)
        self.assertEqual(self.body.replace(b",734",b",733"),result)
        new=self.clock[:-1]+[(93733,95841)]
        self.assertEqual(np.flatnonzero(a.visible_map(new)!=a.visible_map(self.clock)).tolist(),[2812])

    def test_reject_other_page_or_double_application(self):
        for body in (self.body*2,self.body.replace(b"29",b"30"),self.body.replace(b",734",b",733")):
            with self.assertRaises(ValueError):
                a.corrected(body,self.clock,self.proposal)
        for key,value in (("applied","True"),("audio_sample","4499201"),("keep_end_ms","95840"),
                          ("page","31"),("request","4046")):
            with self.assertRaises(ValueError):
                a.corrected(self.body,self.clock,dict(self.proposal,**{key:value}))

    def test_no_overlap_or_invisible_page(self):
        for times in ([(0,20),(19,85)],[(0,50),(51,53)],[(0,500000)]):
            with self.assertRaises(ValueError):
                a.visible_map(times)
