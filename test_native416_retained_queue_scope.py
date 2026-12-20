import unittest

from tools.frida_runtime_probe import audit_native416_retained_queue_scope as audit


class QueueTest(unittest.TestCase):
    def test_check_packed_sound_word_not_just_size(self):
        row = dict(resource=303, physical=2, ogg_index=60, samples=71697, ogg_channels=2)
        q = dict(sound_id_u16_at_0x2=60, play_start_index_i32=2, buffer_bytes=286788,
                 sound=dict(sound_id_u16_at_0x2=60, u32_at_0x0=(60 << 16) | 303))
        audit.bind(q, row)
        for key in row:
            with self.assertRaises(ValueError):
                audit.bind(q, dict(row, **{key: row[key]+1}))
        for mask in (1, 1 << 16):
            changed = dict(q["sound"], u32_at_0x0=q["sound"]["u32_at_0x0"] ^ mask)
            with self.assertRaises(ValueError):
                audit.bind(dict(q, sound=changed), row)
