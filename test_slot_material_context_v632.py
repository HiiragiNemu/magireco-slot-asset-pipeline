import unittest

from tools.frida_runtime_probe import slot_material_context_v632 as audit


class RouteContext(unittest.TestCase):
    def test_silence_never_grants_material_credit(self):
        self.assertEqual(audit.classify(0,0,9,9),"OTHER_EVENT_SPEAKS")
        self.assertEqual(audit.classify(0,1,6,6),"EFFECT_WITH_VOICED_NEIGHBOUR")
        self.assertEqual(audit.classify(0,3,12,5),"ALTERNATE_WITH_OR_WITHOUT_VOICE")
        self.assertEqual(audit.classify(0,1,4,0),"EFFECT_ONLY_ROUTES_NOT_SILENT")
        self.assertEqual(audit.classify(1,1,4,4),"DIALOGUE_CONTEXT")

    def test_missing_event_cannot_be_promoted(self):
        for args in [(0,0,0,0),(0,0,1,0),(1,1,2,1),(0,0,1,2)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                audit.classify(*args)

    def test_zero_keys_is_not_frame_zero(self):
        common=dict(event="ac0401_021",request="4242",host="cap0401_kitchen_san_008",host_sha256="hash")
        x=dict(common,timing="MISSING_PARENT",clock="missing",bus="VOICE",start_sample="",parent_frame="")
        z=dict(common,local_first="",state="NO_SELECTION_ON_FRESH_LOAD",key_count="0",
               may_transfer="False",playback_proven="False")
        audit.missing_key(x,z)
        for kw in [dict(parent_frame="0"),dict(start_sample="0"),dict(clock="child_frame"),dict(host_sha256="new")]:
            with self.assertRaises(ValueError):
                audit.missing_key(dict(x,**kw),z)
        with self.assertRaises(ValueError):
            audit.missing_key(x,dict(z,local_first="0"))

    def test_same_event_not_two_movies(self):
        event="ac4908_011"
        x=dict(family="ac4908",row="19",assignments="6:"+event+"|7:"+event)
        receipt=dict(family="ac4908",row="19",registered=x["assignments"],event=event,final_event=event,
                     col="6",effective="7",role="SAME_EVENT_REENTRY",observed="False",playback_proven="False")
        cells=[("6",event),("7",event)]
        audit.validate_reentry(x,cells,receipt)
        for kw in [dict(row="20"),dict(role="FINAL_IF_CHANGED"),dict(playback_proven="True")]:
            with self.assertRaises(ValueError):
                audit.validate_reentry(x,cells,dict(receipt,**kw))
        with self.assertRaises(ValueError):
            audit.validate_reentry(x,cells[::-1],receipt)
