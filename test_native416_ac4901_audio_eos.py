import unittest

from tools.frida_runtime_probe import audit_native416_ac4901_audio_eos as aud


def fixture():
    before, calls = [], []
    for n in range(18):
        for bus, req in (("SE", "451"), ("VOICE", "2439")):
            unit = "ac4901_091@ac4901_"+str(n+73).zfill(3)
            args = dict(unit=unit, request=req, bus=bus)
            before.append(dict(**args, samples=100, sha256=bus, sound_id=req))
            if n == 17:
                calls.append(dict(**args, start=30, end=130, sound=req, source=bus))
    return before, calls


class EOS(unittest.TestCase):
    def test_paired_button_only(self):
        old, selected = fixture()
        self.assertEqual(len(aud.real_calls(old, selected)), 34)
        for key in ("sha256", "sound_id", "request", "unit"):
            with self.assertRaises(ValueError):
                aud.real_calls([dict(old[0], **{key: "x"})]+old[1:], selected)

    def test_no_button_without_its_own_se(self):
        old, selected = fixture()
        with self.assertRaises(ValueError):
            aud.real_calls(old, selected[1:])
        with self.assertRaises(ValueError):
            aud.real_calls(old, selected+selected[:1])

    def test_caption_belongs_to_the_correct_button(self):
        common = dict(unit="a@b", event="a", request="2439")
        page = dict(**common, start="1", end="3", recording="A")
        voice = dict(**common, start="1600", source="A")
        self.assertEqual(aud.margin(voice, page, 4799, 4800), 1)
        for changes in (dict(event="c"), dict(unit="a@c"), dict(recording="B"), dict(start=2)):
            with self.assertRaises(ValueError):
                aud.margin(voice, dict(page, **changes), 4799, 4800)
        with self.assertRaises(ValueError):
            aud.margin(voice, page, 4801, 9600)


if __name__ == "__main__":
    unittest.main()
