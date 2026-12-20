import unittest

from tools.frida_runtime_probe import slot_material_clock_v648 as c


def packets():
    return [dict(pts=i*512,dts=(n-3)*512,duration=512,flags="K" if not n else "")
            for n,i in enumerate((0,3,1,2,4))]


class Clocks(unittest.TestCase):
    def test_out_of_order_pts_normal(self):
        self.assertEqual(c.ticks(packets(),5)["affected_pts"],0)

    def test_all_phases(self):
        seq=packets()
        seq[-1].update(pts=2048-70,duration=502)
        seq[-1]["dts"]-=70
        t=c.ticks(seq,5)
        self.assertEqual((t["low"],t["peak_decode"],t["peak_duration"]),(-70,70,10))
        self.assertAlmostEqual(t["peak_pts_ms"],4.557292)

    def test_discontinuous_input_is_not_rounding(self):
        for off in (-512,-256,256,512):
            seq=packets()
            seq[-1]["pts"]+=off
            with self.assertRaises(ValueError):
                c.ticks(seq,5)

    def test_corrupt_decode_clock(self):
        for key,value in (("dts",0),("duration",0),("pts",0)):
            seq=packets()
            seq[-1][key]=value
            with self.assertRaises(ValueError):
                c.ticks(seq,5)

    def test_count_and_sync(self):
        with self.assertRaises(ValueError):
            c.ticks(packets(),6)
        seq=packets()
        seq[0]["flags"]=""
        with self.assertRaises(ValueError):
            c.ticks(seq,5)
