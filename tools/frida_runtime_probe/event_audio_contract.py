"""Guard direct event commands, separately from child timing or no-BGM decisions.

The exceptions below are the narrow replayable projection of v591 PLAY.csv
(85F93B84D7C0D5AF6F025DE6803B1A7413DA7C625CE7DCE73FA03F27B95CF830).
audit_native416_direct_leaf_gate verifies all entries against both component sets.
The normal pipeline does not require the research disk or historical path aliases.
"""
from collections import Counter
import hashlib
from collections.abc import Mapping
from pathlib import Path


# Event -> (eight-byte EventInfo key, ordered (leaf request, delay_ms) pairs).
EVENTS = {
    'ac0501_021': ('x5Srs4SF', (('634', 0), ('638', 0))),
    'ac0501_022': ('x5Sr/Neo', (('634', 0), ('638', 0))),
    'ac0501_023': ('x5SroP!n', (('634', 0), ('638', 0))),
    'ac0501_024': ('x5SrH=yc', (('634', 0), ('638', 0))),
    'ac0501_025': ('x5Srt#=R', (('634', 0), ('638', 0))),
    'ac2101_001': ('-iawROic', (('1240', 0), ('1254', 0))),
    'ac2101_003': ('-iawF_S1', (('1241', 0), ('1254', 0))),
    'ac2101_004': ('-iaw-od*', (('1242', 0), ('1254', 0))),
    'ac2101_006': ('-iawH$L*', (('1243', 0), ('1254', 0))),
    'ac4007_001': ('l3IK1OR-', (('10416', 0),)),
    'ac4920_007': ('#f7VDh72', (('2009', 0),)),
    'ac4920_008': ('#f7V?c4E', (('2009', 0),)),
    'ac4920_009': ('#f7VHM1*', (('2009', 0),)),
    'ac4920_010': ('#f7V?hYq', (('2009', 0),)),
    'ac4920_011': ('#f7Vag4s', (('2009', 0),)),
    'ac4920_012': ('#f7VEk9o', (('2009', 0),)),
    'ac4920_013': ('#f7V6n8S', (('2009', 0),)),
    'ac4920_014': ('#f7V=OXo', (('2009', 0),)),
    'ac4920_015': ('#f7V5wnM', (('2009', 0),)),
    'ac4920_016': ('#f7VQTxi', (('2009', 0),)),
    'ac5102_025': ('*eflFNHP', (('1478', 0), ('1530', 0), ('1536', 0))),
    'ac5102_051': ('*eflHUh=', (('1478', 0), ('1539', 0), ('1545', 0))),
    'ac5102_077': ('*eflZ=EJ', (('1478', 0), ('1548', 0), ('1553', 0))),
    'ac5102_103': ('*efl7abj', (('1556', 0), ('1478', 0), ('1561', 0))),
    'ac5102_129': ('*eflR?jU', (('1478', 0), ('1564', 0), ('1569', 0))),
    'ac5102_155': ('*eflygsF', (('1478', 0), ('1572', 0), ('1577', 0))),
    'ac5102_181': ('*eflt$!!', (('1478', 0), ('1580', 0), ('1585', 0))),
    'ac5102_207': ('*efl_LeO', (('1478', 0), ('1588', 0), ('1593', 0))),
    'ac5102_233': ('*eflEYpA', (('1478', 0), ('1596', 0), ('1601', 0))),
    'ac5102_259': ('*eflNh2$', (('1478', 0), ('1604', 0), ('1609', 0))),
    'ac6002_016': ('QJO_egUu', (('2132', 0), ('225', 14520))),
}

# request -> (file, SHA-256, hashreq nominal ms, bus if separately identified).
# The nominal length is an identity field, not a stop command.
LEAVES = {
    '225': ('snd_00550_bank50_ogg_00171.ogg',
             'B87A85B67067FFADA90542602CAD6B87EB3DBFD2F988998AA7E88725D709C61F', 7737, 'BGM'),
    '634': ('snd_02000_bank03_ogg_03413.ogg',
             '3BAB5A3C8AD78734EE79315CD6AA60A604284B8B51E43B030D5AC3E207040D6F', 2541, 'NOT_EVALUATED'),
    '638': ('snd_02004_bank04_ogg_03457.ogg',
             '9A8EE21C9AE36FD2473F6082AE66644B80813475C9D9110E40F7A509CDCA28AA', 3119, 'NOT_EVALUATED'),
    '1240': ('snd_05601_bank03_ogg_09138.ogg',
             '6208DE402FF043D1CFFE27E76379DEB9D4F04CA68BF5BA6818CBD8CBC467C979', 3337, 'SE'),
    '1241': ('snd_05602_bank03_ogg_09139.ogg',
             '494B05866BA5C39C281C69433B9D43964CA662320F3DA2E438EE6DDECF0EAC3D', 3186, 'SE'),
    '1242': ('snd_05603_bank03_ogg_09140.ogg',
             'E2894B442725394613A0B63B95621FB025B489AB1F980275E90211BEA8A94BBB', 4800, 'SE'),
    '1243': ('snd_05604_bank28_ogg_09141.ogg',
             'C7B7A9150C97B2EFF14773E9AF3514C932535FC5C7C853E2E2F501854C94D407', 5580, 'SE'),
    '1254': ('snd_05622_bank30_ogg_09152.ogg',
             '90D494455BBE1679A12E66BE5E08B1DC16F3AD39C31AA5AF0FE9839EF2C91D7F', 3525, 'VOICE'),
    '1478': ('snd_06810_bank28_ogg_09349.ogg',
             '042CF674A1525DC64116B0B4065875DE41BE39532C43C9652F2909C6ACB06234', 3337, 'SE'),
    '1530': ('snd_07050_bank03_ogg_09401.ogg',
             '6BBC75FF5D1A7A1D0F7479DF6D3A5DC6F1AA4383EBDD37E14B649912B2A8BCF0', 3333, 'SE'),
    '1536': ('snd_07075_bank30_ogg_09407.ogg',
             'A5720F3BE70B143B6DF681F46371B63A1F57C95E579D74141FCF01B1619A0A7C', 5236, 'VOICE'),
    '1539': ('snd_07080_bank03_ogg_09410.ogg',
             'A96073D082118735AC559DBFBCB306DBD3D06F51F7AD134612A273B2824C486B', 3333, 'SE'),
    '1545': ('snd_07086_bank30_ogg_09416.ogg',
             'ECEF73C3DC2A17346972CDBEB0211E42C309E6ECE1928A90BBCCB695722751C5', 5306, 'VOICE'),
    '1548': ('snd_07095_bank03_ogg_09419.ogg',
             '2E724E1F3FD8B358E39DEB329B4639BEC6D29FBBCD380AE3FB672156930C5CA3', 3333, 'SE'),
    '1553': ('snd_07100_bank30_ogg_09424.ogg',
             '43664718BD751ACF73F6E518F1F6364DFC3DDE8B4A517177151EBA2CF14D940B', 5334, 'VOICE'),
    '1556': ('snd_07105_bank03_ogg_09427.ogg',
             '263532A25EF343CC74CF4F09FD7F71AA34A2B7F47BC8ED6B4030E6FAA2334497', 3333, 'SE'),
    '1561': ('snd_07110_bank30_ogg_09432.ogg',
             '718BEB4209AE9397944AF5847DA13414EDEC0422B8B336E68B81333141584203', 5388, 'VOICE'),
    '1564': ('snd_07115_bank03_ogg_09435.ogg',
             '07C822A349808D98D959104A1B7F5E12D66CA02BC51DD267CCDA70401B9D8D59', 3333, 'SE'),
    '1569': ('snd_07120_bank30_ogg_09440.ogg',
             '38D181EBA2E862F647FAD3248A139342C8AAD459663AC0234C483A2454FBB8A9', 5812, 'VOICE'),
    '1572': ('snd_07125_bank03_ogg_09443.ogg',
             'B6B1D3E14640D60A8F50F9337A5230B7780A07DBC480C77331A9ADAC3D570A30', 3333, 'SE'),
    '1577': ('snd_07130_bank30_ogg_09448.ogg',
             '8B3B3CFBD92A76D13BF615B1BC0433628C00893E45A76BA5C6D4DC4D76B90299', 5659, 'VOICE'),
    '1580': ('snd_07135_bank03_ogg_09451.ogg',
             '998C0F23AEB8D80E996027BC97B547D92F0E1BCF39AF068FB4C1E35AC1CEFDC4', 3333, 'SE'),
    '1585': ('snd_07140_bank30_ogg_09456.ogg',
             '9C2EEAAA6A00ED0F725CD6EE5D2BCA99006212763EB9AB12EED17D20CF791187', 5617, 'VOICE'),
    '1588': ('snd_07145_bank03_ogg_09459.ogg',
             'DEC3CDE3B0C2612A818752B056354423404902391BC40BDE4B10CA9EE62F873A', 3333, 'SE'),
    '1593': ('snd_07150_bank30_ogg_09464.ogg',
             'FBEDFFCFB7EB5AB23D3619A7054D1CB7A6C6D4829809F83DFAED096F992E1B79', 5489, 'VOICE'),
    '1596': ('snd_07155_bank03_ogg_09467.ogg',
             '43CC17BF1D6C7220435EA0C1D70D48AEEF5E76E52AE7E50E2F8991986338D490', 3333, 'SE'),
    '1601': ('snd_07160_bank30_ogg_09472.ogg',
             '8B8390F7F2FCBF5F200EDA092849D45A7619818F68BD0E0D767608353E80EEE2', 5553, 'VOICE'),
    '1604': ('snd_07165_bank03_ogg_09475.ogg',
             'E4390ADE2E680C2B90376AE294F738F185CD65D4CFB7394D780878CCBC7F028C', 3333, 'SE'),
    '1609': ('snd_07170_bank30_ogg_09480.ogg',
             '49C1C63C02AC6EF53FA4DDD79913D71553A2AA8529D5B4B202DF6465E0C3FB30', 5506, 'VOICE'),
    '2009': ('snd_08806_bank32_ogg_09726.ogg',
             'EB2BDA15561E57B935355977B7647405FAB14C9942F68B456D92A2FFC09EA095', 5654, 'SE'),
    '2132': ('snd_09515_bank03_ogg_09900.ogg',
             'FCABDAFA2FA51AAB67CE0E285B29ED6B72B213DCB874AE5B27138D1ADE5DCA79', 17166, 'SE'),
    '10416': ('snd_42410_bank03_ogg_08972.ogg',
             'A63BEEE0DD77BF18BFD71D2FAE813032191D3798C395C1C4B989EC6AB693F731', 2919, 'NOT_EVALUATED'),
}

VOICE = frozenset(k for k, v in LEAVES.items() if v[3] == "VOICE")
VOICE_HASHES = {LEAVES[k][1]: k for k in VOICE}
WRONG_PARENT = "snd_08830_bank15_ogg_09750.ogg"

# v596 DIAGNOSTICS.csv: request -> (same numeric sound on a different slot,
# physical filename, hashreq nominal ms, digest). Never select by prefix alone.
SHARED_BANK = {
    "2003": ("1912", "snd_08800_bank03_ogg_09720.ogg", 4617,
             "46B8C35D7F4CC302DFE573E2391876E8AC0F42ECBE26DBD04AA7F5673FD55D4B"),
    "2004": ("1913", "snd_08801_bank03_ogg_09721.ogg", 4617,
             "704AFF2AF7DC590E88BF5D7838E313658A5ED707731FA9F715ECEB9EA465AC0E"),
    "2005": ("1914", "snd_08802_bank03_ogg_09722.ogg", 4617,
             "1D7BDB22A4C2987727DD8F66EC5F89E5DA419AE50FCCD1C6869CBB018863CA35"),
    "2006": ("1915", "snd_08803_bank03_ogg_09723.ogg", 4617,
             "804B57C562276E4871A3F08AE64A3FAD30502214E69A2B8CA3E000266B57D691"),
    "2007": ("1916", "snd_08804_bank03_ogg_09724.ogg", 4500,
             "EBCC2AD36243A2D4611D298C0806BD523FC2E61D52C356E91866138D6F12E179"),
    "2008": ("1917", "snd_08805_bank03_ogg_09725.ogg", 4617,
             "69B2D2C9DB8EAF676C23EB9D2DBA972BC3903083787D5B22402FAC2D45CC8A76"),
    "2009": ("1918", "snd_08806_bank32_ogg_09726.ogg", 5654,
             "EB2BDA15561E57B935355977B7647405FAB14C9942F68B456D92A2FFC09EA095"),
    "2011": ("1962", "snd_08850_bank35_ogg_09770.ogg", 3789,
             "3093AA7009018A1D9626BEAE466E06E1987874F559E9C31AE50C7F1C90670BEE"),
    "2012": ("1963", "snd_08851_bank35_ogg_09771.ogg", 4256,
             "207B076B3ABCA603ACB8FF75044DBCC215F38C656676CE3E5C07C9FED29A8288"),
    "2013": ("1964", "snd_08852_bank35_ogg_09772.ogg", 4472,
             "53E609E7529ABC20464110514D03EBCDE4B93DCEB488392071DB699A27EB05D8"),
    "2014": ("1965", "snd_08853_bank35_ogg_09773.ogg", 5056,
             "01529D7784D1A53B075BDC4880B967FBCFC960C0168D51E9275A535A137275AC"),
    "8301": ("8300", "snd_26500_bank10_ogg_06699.ogg", 3241,
             "0E4C4C667C2237C2F99A8DCD77E389C188F20901757D56E83DC137FD306AD4AD"),
}
_OTHER_SLOT = frozenset(t[0] for t in SHARED_BANK.values())
_SHARED_PREFIX = {t[1][:9] for t in SHARED_BANK.values()}


def _shared_error(req, name, duration, row=None):
    """Validate shared IDs in both directions, including child and old ready rows."""
    req = str(req).strip()
    if req.isascii() and req.isdecimal():
        req = req.lstrip("0") or "0"
    if req in _OTHER_SLOT:
        return f"sound_slot_collision:{req}"
    path = Path(str(row.get("path", ""))) if row is not None else None
    expected = SHARED_BANK.get(req)
    if not expected:
        if any(s[:9].lower() in _SHARED_PREFIX for s in (str(name), path.name if path else "")):
            return f"sound_request_mismatch:{req}"
        return ""
    _, filename, ms, digest = expected
    if name != filename or str(duration) != str(ms):
        return f"shared_bank_identity:{req}"
    if row is not None:
        if path.name != filename or str(row.get("source_sha256", digest)).upper() != digest:
            return f"shared_bank_binding:{req}"
        try:
            if _digest(path) != digest:
                return f"shared_bank_hash:{req}"
        except (OSError, ValueError):
            return f"shared_bank_unreadable:{req}"
    return ""


def key_matches(key, code):
    if not code:
        return True
    if not isinstance(key, str) or len(key) != 8 or not key.isascii():
        return False
    return f"0x{int.from_bytes(key.encode('ascii'), 'little'):016x}" == str(code).lower()


def component_errors(rows, code=""):
    """Check before flattening and deduplication; unrelated events stay independent."""
    seen = {}
    errors = set()
    for row in rows:
        req = row.get("leaf_request_id", "")
        name = row.get("ogg_name", "")
        if row.get("event_key") and not key_matches(row["event_key"], code):
            errors.add(f"component_event_key:{req}")
        for field in ("ogg_duration_match", "smz_matches_leaf_request"):
            if field in row and row[field] != "yes":
                errors.add(f"component_{field}:{req}")
        if "leaf_sound_code" in row or "reqdata_type" in row:
            try:
                prefix = f"snd_{int(row['leaf_sound_code']):05d}_bank{int(row['reqdata_type'])+1:02d}_ogg_"
                if not name or not name.startswith(prefix):
                    errors.add(f"component_sound_bank:{req}")
            except (TypeError, KeyError, ValueError):
                errors.add(f"component_sound_bank:{req}")
        try:
            delay = int(row.get("start_ms") or 0)
            duration = int(row.get("duration_ms") or 0)
        except (ValueError, TypeError):
            errors.add(f"component_time:{req}")
            continue
        identity = (name, duration, row.get("smz_media", ""))
        issue = _shared_error(req, name, duration)
        if issue:
            errors.add(issue)
        if seen.setdefault((req, delay), identity) != identity:
            errors.add(f"component_conflicting_duplicate:{req}")
    return sorted(errors)


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest().upper()


def binding_errors(event, rows, code=""):
    """Require the exact audited direct multiset, never substitute a child cue."""
    event = event.strip().lower()
    if not isinstance(rows, (list, tuple)) or not all(isinstance(z, Mapping) for z in rows):
        return ["direct_audio_invalid_rows"]
    expected = EVENTS.get(event)
    errors = set()
    direct = [row for row in rows if row.get("source") == "event_audio_component"]
    for row in direct:
        name = str(row.get("ogg_name", ""))
        path = str(row.get("path", ""))
        if name.startswith("snd_") and path and Path(path).name != name:
            errors.add(f"component_filename:{row.get('request_id')}")
    if not expected:
        return sorted(errors)
    key, leaves = expected
    if not key_matches(key, code):
        errors.add("direct_event_key_mismatch")
    actual = Counter()
    for row in direct:
        req = str(row.get("request_id", ""))
        actual[(req, str(row.get("start_ms", "")))] += 1
        if req not in LEAVES:
            continue
        name, digest, duration, bus = LEAVES[req]
        if row.get("ogg_name") != name or str(row.get("duration_ms")) != str(duration):
            errors.add(f"direct_leaf_identity:{req}")
        if "volume_bus" in row and row["volume_bus"] != bus:
            errors.add(f"direct_leaf_bus:{req}")
        if "source_sha256" in row and str(row["source_sha256"]).upper() != digest:
            errors.add(f"direct_leaf_declared_hash:{req}")
        path = Path(str(row.get("path", "")))
        try:
            if path.name != name or _digest(path) != digest:
                errors.add(f"direct_leaf_hash:{req}")
        except (ValueError, OSError):
            errors.add(f"direct_leaf_unreadable:{req}")
    if actual != Counter((req, str(delay)) for req, delay in leaves):
        errors.add("direct_leaf_request_set")
    if event.startswith("ac4920_"):
        if any(str(row.get("request_id")) == "2010" or
               WRONG_PARENT in (row.get("ogg_name"), Path(str(row.get("path", ""))).name)
               for row in rows):
            errors.add("stage_change_parent_not_a_play")
    return sorted(errors)


def audio_errors(event, rows, code=""):
    event = event.strip().lower()
    errors = binding_errors(event, rows, code)
    if "direct_audio_invalid_rows" not in errors:
        for row in rows:
            issue = _shared_error(row.get("request_id", ""), row.get("ogg_name", ""),
                                  row.get("duration_ms"), row)
            if issue and issue not in errors:
                errors.append(issue)
    # A source match is not a timeline. Both holds survive old 'ready' flags.
    if event in EVENTS and event.startswith("ac4920_"):
        errors.append("stage_change_marker_and_stop_unresolved")
    if event == "ac6002_016":
        errors.append("direct_leaf_duration_unresolved:2132")
    return errors


def require_manifest(manifest):
    event = manifest["event"]
    errors = audio_errors(event, manifest.get("audio", []), manifest.get("event_code_hex", ""))
    if errors:
        raise ValueError(f"{event} direct audio: {', '.join(errors)}")
