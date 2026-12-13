"""Bind the Slot MovieLayer advanced blend path to the original GL program descriptors.

Resolve the successful copy branch separately from the missing-buffer fallbacks.
No shader sources, original binaries or frame captures are written to the report.
"""
import argparse
from collections import Counter
from io import BytesIO
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from elftools.elf.elffile import ELFFile
import numpy as np

from . import audit_ac5101_card_coverage as coverage
from .audit_final_media_history import check, sha

card, geo, history = coverage.card, coverage.geo, coverage.history
abi = geo.duo.abi
OUT = "ac5101_screen_blend_v429_20261214"
V424 = "423137C431898E04E30BE3433B66DA4488C1D449893F39296CA6D95F7D7E06D1"
DESCRIPTORS = 0x44BC730
# In the three color modes the source sampler changes, not DoBlend or the destination lookup.
SCREEN_CORE = "3181779DF59293A9E91B08FAD40014040472212B54BD6AE08863DA5C3BBF168C"
PLAIN = "EB83578832BE5FB8163041F70EA9979E6D4F66D9195DD9991B8D6031A8F1B88B"
WORDS = {
    0x42C107C: ("c93e0010", "project destination callback"),
    0x42C1080: ("082401a9", "put at callback IF +24"),
    0x42C1854: ("800500b4", "null buffer returns failure"),
    0x42C1874: ("1b2040f9", "color texture binding"),
    0x42C18B0: ("c00200b9", "store handle"),
    0x434371C: ("080040b9", "read handle"),
    0x4343728: ("200940fa", "alternative pointer validity"),
    0x434372C: ("e0079f1a", "isValid boolean"),
    0x43439B4: ("224140f9", "renderer draw vtable offset"),
    0x4343AFC: ("7f0200f9", "initial color mode zero"),
    0x4343BB0: ("08b800b9", "texture count is incremented"),
    0x434443C: ("28bc40b9", "recover state from primitive"),
    0x4344530: ("29f140f9", "convert vtable offset"),
    0x434453C: ("1f080071", "advanced mode threshold 2"),
    0x4344540: ("03010054", "lower modes use fixed factors"),
    0x4344550: ("e203142a", "pass converted mode"),
    0x4344554: ("080141f9", "advanced draw virtual slot"),
    0x43445F0: ("290541f9", "normal draw virtual slot"),
    0x4344640: ("1f040071", "program advanced flag comparison"),
    0x4344644: ("e0979f1a", "indices above one"),
    0x4345EE8: ("223540f9", "install buffer interface via virtual slot"),
    0x43478FC: ("018012ad", "store second half of callbacks"),
    0x4347900: ("028c11ad", "store first half of callbacks"),
    0x4349E9C: ("08e68452", "GL program base"),
    0x4349EAC: ("9a0b00f0", "descriptor page"),
    0x4349EB0: ("5a631d91", "descriptor cursor starts one row ahead"),
    0x4349EB8: ("1b728052", "color stride 912"),
    0x4349EBC: ("1c068052", "blend stride 48"),
    0x4349ECC: ("548742b8", "next color; advance 40 bytes"),
    0x4349ED0: ("9f0e0071", "color sentinel 3"),
    0x4349ED8: ("56c35db8", "blend index at current row +4"),
    0x4349EE8: ("d722bc9b", "program slot"),
    0x4349EF0: ("43137ea9", "load vertex and fragment source pointers"),
    0x434A81C: ("3f0c0071", "state 3 additive"),
    0x434A820: ("a0000054", "jump to additive"),
    0x434A850: ("c0009052", "additive RGB equation"),
    0x434A8C4: ("61608052", "normal destination factor"),
    0x434B42C: ("28080051", "conversion index state minus 2"),
    0x434B430: ("1f590071", "conversion upper bound 22"),
    0x434B434: ("a8000054", "higher unsigned indexes convert to zero"),
    0x434B438: ("698bfef0", "conversion table page"),
    0x434B43C: ("29812091", "conversion table low"),
    0x434B440: ("205968b8", "converted shader index"),
    0x434B448: ("e0031f2a", "default index zero"),
    0x434C404: ("f503022a", "advanced draw saves index"),
    0x434C598: ("880e40f9", "read render target"),
    0x434C5AC: ("080f00b4", "no target: preserve separately as unobserved"),
    0x434C5B0: ("77220991", "callback quartet +584"),
    0x434C5D0: ("c80d0037", "missing callback leads to zero-index path"),
    0x434C60C: ("00013fd6", "fetch destination texture"),
    0x434C610: ("c0090036", "failure rebinds before zero-index path"),
    0x434C740: ("e803152a", "select advanced index after copy"),
    0x434C788: ("e8031faa", "zero-index branch"),
    0x434C78C: ("890640b9", "primitive color mode"),
    0x434C790: ("0a728052", "color stride 912"),
    0x434C798: ("0a068052", "blend stride 48"),
    0x434C79C: ("0825aa9b", "combine offsets"),
    0x434C7A0: ("093167b9", "linked program at base +10032"),
    0x434C7A4: ("091b0034", "no program: skip"),
    0x434C8EC: ("686659f9", "copy buffer pointer"),
    0x434C9E4: ("80000054", "destination UV uniform optional"),
    0x434C9F8: ("e8000034", "skip disabling fixed blend if already disabled"),
    0x434CA00: ("407c8152", "GL_BLEND"),
    0x434CCE8: ("81be40b9", "normal path reads unconverted state"),
    0x4358F98: ("88040051", "enum minus one"),
    0x4358FA0: ("1f750071", "unsigned table bound 29"),
    0x4358FA4: ("68060054", "otherwise fallback"),
    0x4358FA8: ("098bfed0", "layer enum table page"),
    0x4358FAC: ("29213591", "layer enum table low"),
    0x4358FB0: ("3b5968b8", "renderer state index"),
    0x4359070: ("3b008052", "fallback state 1"),
    0x435914C: ("e0a30091", "movie primitive base SP+40"),
    0x435917C: ("f42304a9", "render target at primitive+24"),
    0x435918C: ("fbe700b9", "state at primitive+188"),
    0x43591E0: ("e1031f2a", "movie texture type zero"),
    0x435A138: ("a4724039", "DrawMovie: use primitive blend byte, no external override"),
    0x435A150: ("7ffbff97", "dispatch to common movie path"),
}
CALLS = {
    0x42C10AC: "setRenderBufferCallback", 0x42C18AC: "GetHandleData", 0x42C1900: "TextureObject7isValid",
    0x4359170: "PrimitiveC1", 0x43591F0: "Primitive10addTexture",
    0x4359410: "Renderer4draw", 0x4359420: "Renderer4draw",
    0x4349EEC: "isAdvancedBlend", 0x4349F04: "ProgramGL12createSource",
    0x434A84C: "glBlendFuncSeparate", 0x434A85C: "glBlendEquationSeparate",
    0x434A8D0: "glBlendFuncSeparate", 0x434A8E0: "glBlendEquationSeparate",
    0x434C6D4: "copyRenderBufferQuad", 0x434B7A8: "drawCallQuad",
    0x434C9D8: "setupProgram", 0x434C9F0: "glUniform4fv", 0x434CA10: "glDisable", 0x434CA1C: "drawCall",
    0x434CCE4: "setupProgram", 0x434CCF4: "setBlendMode", 0x434CD00: "drawCall",
}
SLOTS = {
    0x44BC580: (0x43478F4, "setRenderBufferCallback"),
    0x44BC598: (0x43443F8, "RendererImpl4draw"),
    0x44BC6F8: (0x434B42C, "convertBlendMode"),
    0x44BC718: (0x434C3CC, "drawPrimAdvancedBlend"),
    0x44BC720: (0x434CB3C, "drawPrimNormalBlend"),
}


def route(authored, layer_table, program_table):
    check(len(layer_table) == 30 and len(program_table) == 23 and 0 <= authored <= 30, "invalid table")
    state = layer_table[authored-1] if authored else 1
    slot = program_table[state-2] if 2 <= state <= 24 else 0
    check((state, slot) == {0: (1, 0), 2: (3, 0), 13: (7, 16)}.get(authored), "unexpected layer or program")
    return state, slot


def screen_core(fragment):
    tag = b"vec4 GetDestinationColor()"
    check(fragment.count(tag) == 1, "ambiguous color function")
    tail = fragment[fragment.index(tag):]
    check(sha(tail) == SCREEN_CORE and b"texture(uTextureDST, uv)" in tail and
          all(f"(1.0 - (1.0 - dst.{c}) * (1.0 - src.{c}))".encode() in tail for c in "rgb") and
          b"src.a * src.rgb + (1.0 - src.a) * dest.rgb" in tail and
          b"fragColor = DoBlend(src_color, dst_color);" in tail, "different screen blend")
    return sha(tail)


def table(get, rels):
    rows = []
    for i in range(58):
        address = DESCRIPTORS+40*i
        color, program = struct.unpack("<II", get(address, 8))
        if i == 57:
            check((color, program) == (3, 19), "program terminator")
            break
        check((color, program) == divmod(i, 19), "duplicate or missing color/program")
        pointers = []
        for j in (8, 16):
            hit = rels.get(address+j)
            check(hit is not None and hit[0] == 1027 and hit[1] > 0, "expected relative shader pointer")
            pointers.append(hit[1])
        vertex, fragment = pointers
        code, sep, _ = get(fragment, 8192).partition(b"\0")
        check(sep and code.startswith(b"#version 300 es") and b"void main(" in code, "bad fragment")
        core = ""
        if program == 16:
            core = screen_core(code)
            if color == 0:
                check(b"return texture(uTextureRGBA, uv);" in code, "unexpected RGBA sampler")
        if (color, program) == (0, 0):
            check(sha(code) == PLAIN and b"fragColor = src_color;" in code, "unexpected pass-through")
        rows.append(dict(color=color, program=program, row=hex(address), vs=hex(vertex), fs=hex(fragment),
                         bytes=len(code), sha256=sha(code), core=core, advanced=program >= 2))
    check(len(rows) == 57 and sum(bool(x["core"]) for x in rows) == 3, "program coverage")
    return rows


def graphics(root, pins):
    path = root/"ida_static_scheduler_analysis_v1_20260808/sample/libGameProc.so"
    data = path.read_bytes()
    proof = card.proj.tr.zero.player.native(data, abi.GAME, "libGameProc", WORDS, CALLS, SLOTS)
    pins[str(path)] = abi.GAME
    elf = ELFFile(BytesIO(data))

    def get(a, n):
        offset, = elf.address_offsets(a, n)
        return data[offset:offset+n]

    layer_table = struct.unpack("<30I", get(0x14BAD48, 120))
    programs = struct.unpack("<23I", get(0x14BA820, 92))
    rela = np.frombuffer(elf.get_section_by_name(".rela.dyn").data(), "<u8").reshape(-1, 3)
    entries = rela[(rela[:, 0] >= DESCRIPTORS) & (rela[:, 0] < DESCRIPTORS+58*40)]
    rels = {int(a): (int(t), int(b)) for a, t, b in entries}
    check(len(rels) == len(entries) == 114, "shader relocation count")
    ida = geo.pinned(pins, root/"ac4903_z2d_renderer_order_authority_v160r2_20260824/IDA_Z2D_RENDERER_ORDER.json",
                     "9E80D72C5DF49D13D6045BDD6DED5B0002ECAD9E6A617492090B1FF4F793F704")
    contract = abi.validate_renderer_authority(ida, path)
    check(contract["renderer_state_1"]["gl_blend_func_separate"] == [770, 771, 1, 771] and
          contract["renderer_state_3"]["gl_blend_func_separate"] == [770, 1, 1, 1] and
          all(contract[f"renderer_state_{i}"]["equation"] == 32774 for i in (1, 3)), "wrong GL factors")
    for op in (0, 2, 13):
        route(op, layer_table, programs)
    return proof, table(get, rels), layer_table, programs


def layer_schedule(layers, sources, layer_table, program_table):
    source = geo.keyed(sources, "identity")
    out = []
    for x in layers:
        state, program = route(int(x["blend"]), layer_table, program_table)
        check(int(x["renderer"]) == state and (x["default_skip"] == "True") == (not x["identity"]),
              "wrong lookup")
        if not x["identity"]:
            check(state == 3 and x["role"] in ("entry", "result"), "unexplained skip")
            continue
        q = source[x["identity"]]
        check(q["source"] == x["source"] and q["role"] == x["role"] and float(x["opacity"]) == 1.0 and
              state == {"line": 7, "effect": 3}.get(x["role"], 1), "layer role drift")
        if state in (3, 7):
            check(int(q["alpha_min"]) == 255, "expected opaque line or glow")
        out.append(dict(event=x["event"], role=x["role"], identity=x["identity"], runs=x["default_runs"],
                        authored=x["blend"], renderer=state, program_success=program, color_mode=0,
                        rgb={1: "source_over", 3: "alpha_add", 7: "screen_if_destination_copy_succeeds"}[state],
                        zero_index_fallback=state == 7, runtime_observed=False))
    return out


def screen(dst, src):
    """8-bit reference, opaque line layer only. NOT additive, nor replacement."""
    check(dst.shape == src.shape and dst.dtype == src.dtype == np.uint8 and dst.shape[-1] == 3, "bad RGB")
    product = (255-dst.astype(np.uint16))*(255-src)
    return (255-(product+127)//255).astype(np.uint8)


def glow(dst, src):
    """State 3 with alpha=255, clamp after adding."""
    check(dst.shape == src.shape and dst.dtype == src.dtype == np.uint8 and dst.shape[-1] == 3, "bad RGB")
    return np.minimum(255, dst.astype(np.uint16)+src).astype(np.uint8)


def examine(root):
    pins = {}
    native, programs, layer_table, modes = graphics(root, pins)
    cards, hosts, layers = geo.readback(root, pins, card.OUT, coverage.V423, ["CARDS.csv", "HOSTS.csv", "LAYERS.csv"])
    sources, summary = geo.readback(root, pins, coverage.OUT, V424, ["SOURCES.csv", "SUMMARY.json"])
    contract, = geo.readback(root, pins, abi.OUT, geo.duo.ABI_SUMS, ["CONTRACT.json"])
    check(contract["game"] == abi.GAME and contract["planar_alpha"] == "raw_y_byte_to_rgba_offset_3_null_lut" and
          summary["cards"] == len(cards) == 35 and len(sources) == 68, "wrong source inventory")
    plans = coverage.plans_for(cards, hosts, layers)
    schedule = layer_schedule(layers, sources, layer_table, modes)
    ticks = Counter(k for event in plans.values() for k, plan in event.items() for p in plan if p is not None)
    states = Counter(x["renderer"] for x in schedule)
    check(ticks == summary["scheduled_by_role"] and ticks["line"] == 3925 and
          states == {1: 130, 3: 50, 7: 70} and len(layers)-len(schedule) == 60, "different coverage")
    stats = dict(family=card.F, blend_programs=len(programs), native_sites=len(native), renderer_states=states,
                 screen_ticks=ticks["line"], additive_ticks=ticks["effect"], source_over_ticks=sum(
                     ticks[k] for k in ("base", "entry", "result", "flash")), default_misses=60,
                 shader_16="screen_then_source_over", renderer_3="src.rgb * src.a + dst.rgb",
                 successful_branch="valid destination, bound texture, linked program, successful buffer copy",
                 invalid_texture="bind callback then program 0, fixed GL blend disabled; not normal alpha",
                 absent_program="skip", observed_runtime=False, gpu_bit_exact=False, approved=False, media_changes=0)
    return card.cz.br.speech.previous.policy.outputs(stats, pins, PROGRAMS=programs, NATIVE=native, BLENDS=schedule)


def run(root, mode):
    dest, out = root/OUT, examine(root)
    if mode == "save" and not dest.exists():
        with TemporaryDirectory(dir=root, prefix="screen_check_") as td:
            folder = Path(td)/OUT
            folder.mkdir()
            history.save(folder, out)
            check(not dest.exists(), "concurrent report")
            folder.rename(dest)
    if mode != "preflight":
        check(not dest.is_symlink() and dest.resolve(strict=True).parent == root and
              set(dest.iterdir()) == {dest/k for k in out} and
              all(not (dest/k).is_symlink() and (dest/k).read_bytes() == v for k, v in out.items()), "drift")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
