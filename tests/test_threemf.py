import json
import re
import shutil
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest
from shapely.geometry import box

from plateful.model import Placement, placed
from plateful.printer import BAMBU_MAC, bambu_binary, bambu_check, plate_from_settings, prime_tower_keep_out
from plateful.threemf import (
    CUSTOM_GCODE,
    MODEL,
    MODEL_SETTINGS,
    PROJECT_SETTINGS,
    _edit_plates,
    _edit_settings,
    load,
    plate_origin,
    save,
)

X1C = Path(__file__).parent / "fixtures" / "x1c.3mf"

# name -> (plate, angle, dx, dy). Step 1 goes from 1 plate to 3; step 2 goes from 3 to 5, which changes the plate
# grid from 2 to 3 columns, so disc.stl, left alone on plate 2, has to be re-based. Every plate gets a part:
# Bambu refuses to slice an empty plate.
STEP1 = {
    "l.stl": (0, 30, 100, 100),
    "ring.stl": (0, 0, 200, 200),
    "disc.stl": (2, 0, 128, 128),
    "bar.stl": (1, 0, 100, 120),
    "block.stl": (0, 0, 40, 200),
}
STEP2 = {"block.stl": (3, 45, 240, -50), "l.stl": (4, 0, -30, -50)}


def entries(path):
    with zipfile.ZipFile(path) as z:
        return [(i.filename, z.read(i)) for i in z.infolist()]


def apply(project, layout, out, boxes):
    """Save `layout`; return the predicted {name: (plate, plate-local footprint, plate-local object box)} of every part.
    The object box is the object's own axis-aligned box carried through every placement: Bambu reports the bbox of
    that rotated box, not the tight bbox of the rotated mesh."""
    by_name = {p.name: p for p in project.parts}
    placements = {name: Placement(by_name[name].key, *v) for name, v in layout.items()}
    save(project, list(placements.values()), out)
    expected = {}
    for p in project.parts:
        pl = placements.get(p.name)
        expected[p.name] = (
            (pl.plate, placed(p, pl), placed(replace(p, footprint=boxes[p.name]), pl))
            if pl
            else (p.plate, p.footprint, boxes[p.name])
        )
    return expected


@pytest.fixture(scope="module")
def layouts(tmp_path_factory):
    d = tmp_path_factory.mktemp("layouts")
    p0 = load(X1C)
    boxes0 = {p.name: box(*p.footprint.bounds) for p in p0.parts}  # fixture items have identity transforms
    step1 = apply(p0, STEP1, d / "step1.3mf", boxes0)
    step2 = apply(load(d / "step1.3mf"), STEP2, d / "step2.3mf", {k: v[2] for k, v in step1.items()})
    return [(d / "step1.3mf", step1, 3), (d / "step2.3mf", step2, 5)]


def test_identity_save_is_byte_identical(tmp_path):
    p = load(X1C)
    save(p, [Placement(x.key, x.plate, 0, 0, 0) for x in p.parts], tmp_path / "o.3mf")
    assert entries(tmp_path / "o.3mf") == entries(X1C)


def test_refuses_to_overwrite_input(tmp_path):
    shutil.copy(X1C, tmp_path / "in.3mf")
    with pytest.raises(ValueError):
        save(load(tmp_path / "in.3mf"), [], tmp_path / "in.3mf")


def test_moves_land_where_predicted(layouts):
    original = dict(entries(X1C))
    for path, expected, n in layouts:
        p = load(path)
        assert p.plate_count == n
        got = {x.name: x for x in p.parts}
        assert set(got) == set(expected)
        for name, (plate, footprint, _) in expected.items():
            assert got[name].plate == plate, name
            assert got[name].footprint.symmetric_difference(footprint).area < 1e-3, name
        out = dict(entries(path))
        assert list(out) == list(original)
        assert {k for k in out if out[k] != original[k]} == {MODEL, MODEL_SETTINGS} | (
            {PROJECT_SETTINGS} if n > 1 else set()
        )
        # every plate added gets the first plate's prime tower spot, the one Plateful packed around
        before, after = json.loads(original[PROJECT_SETTINGS]), json.loads(out[PROJECT_SETTINGS])
        towers = {k: before[k] * n for k in ("wipe_tower_x", "wipe_tower_y")} if n > 1 else {}
        assert after == before | towers
        assert re.findall(r'plater_id" value="(\d+)"', out[MODEL_SETTINGS].decode()) == [
            str(i) for i in range(1, n + 1)
        ]


def test_a_plate_that_gains_several_filaments_gets_its_parts_prime_tower_spot(tmp_path):
    # Plate 1 printed two filaments, so its tower spot is proven. Plate 2's stored spot was never used: a real tower
    # at y 241 runs off a 256 mm bed, and Bambu Studio's command line then refuses to slice the plate.
    p = load(X1C)
    two = p.parts[0]
    p = replace(
        p,
        parts=[replace(q, filaments=frozenset({1, 2})) if q is two else q for q in p.parts],
        settings=p.settings | {"wipe_tower_x": ["15", "165"], "wipe_tower_y": ["200", "241"]},
    )
    save(p, [Placement(two.key, 1, 0, 0, 0)], tmp_path / "out.3mf")
    after = json.loads(dict(entries(tmp_path / "out.3mf"))[PROJECT_SETTINGS])
    assert (after["wipe_tower_x"], after["wipe_tower_y"]) == (["15", "15"], ["200", "200"])


def test_drops_stale_gcode(tmp_path):
    sliced = tmp_path / "sliced.3mf"
    with zipfile.ZipFile(X1C) as zin, zipfile.ZipFile(sliced, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info)
            if info.filename == MODEL_SETTINGS:
                data = data.replace(b'"gcode_file" value=""', b'"gcode_file" value="Metadata/plate_1.gcode"')
            zout.writestr(info, data)
        zout.writestr("Metadata/plate_1.gcode", "G28")
        zout.writestr("Metadata/plate_1.gcode.md5", "x")
    p = load(sliced)
    save(p, [Placement(p.parts[0].key, 0, 0, 5, 5)], tmp_path / "o.3mf")
    out = dict(entries(tmp_path / "o.3mf"))
    assert not any(name.endswith((".gcode", ".gcode.md5")) for name in out)
    assert b'"gcode_file" value=""' in out[MODEL_SETTINGS]


def _have_bambu():
    try:
        return bool(bambu_binary())
    except FileNotFoundError:
        return False


@pytest.mark.skipif(not _have_bambu(), reason=f"Bambu Studio not installed ({BAMBU_MAC} or $BAMBU_STUDIO)")
def test_bambu_slices_parts_where_predicted(layouts):
    for path, expected, n in layouts:
        sliced = {o["name"]: (k, o["bbox"]) for k, objs in bambu_check(path).items() for o in objs}
        assert set(sliced) == set(expected)
        for name, (plate, _, object_box) in expected.items():
            k, bb = sliced[name]
            ox, oy = plate_origin(plate, n, 256, 256)
            x0, y0, x1, y1 = object_box.bounds
            assert k == plate, name
            assert bb["x"] == pytest.approx(x0 + ox, abs=0.01), name
            assert bb["y"] == pytest.approx(y0 + oy, abs=0.01), name
            assert bb["width"] == pytest.approx(x1 - x0, abs=0.01), name
            assert bb["depth"] == pytest.approx(y1 - y0, abs=0.01), name


def transforms(path):
    with zipfile.ZipFile(path) as z:
        model = z.read(MODEL).decode()
    return re.findall(r'<item\b[^>]*transform="([^"]*)"', model[model.index("<build") :])


def test_locked_unprintable_and_off_plate_items_stay(layouts, tmp_path):
    step1 = layouts[0][0]
    p = load(step1)
    keys = {x.name: x.key for x in p.parts}
    edited = tmp_path / "edited.3mf"
    with zipfile.ZipFile(step1) as zin, zipfile.ZipFile(edited, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info).decode() if info.filename in (MODEL, MODEL_SETTINGS) else zin.read(info)
            if info.filename == MODEL_SETTINGS:  # lock plate 3 (index 2, holding disc.stl)
                i = data.index('"plater_id" value="3"')
                data = data[:i] + data[i:].replace('"locked" value="false"', '"locked" value="true"', 1)
            if info.filename == MODEL:
                tags = list(re.finditer(r"<item\b[^>]*>", data))
                ring, block = tags[keys["ring.stl"]], tags[keys["block.stl"]]
                for tag, new in sorted(
                    [
                        (ring, ring.group().replace('printable="1"', 'printable="0"')),
                        (
                            block,
                            re.sub(r'transform="[^"]*"', 'transform="1 0 0 0 1 0 0 0 1 -1000 -1000 0"', block.group()),
                        ),
                    ],
                    key=lambda t: -t[0].start(),
                ):
                    data = data[: tag.start()] + new + data[tag.end() :]
            zout.writestr(info, data)
    p = load(edited)
    assert p.locked == {2}
    assert {x.name for x in p.parts} == {"l.stl", "bar.stl"}
    save(p, [Placement(keys["l.stl"], 4, 0, 0, 0)], tmp_path / "o.3mf")  # 3 -> 5 plates moves plate 3's origin
    before, after = transforms(edited), transforms(tmp_path / "o.3mf")
    assert after[keys["block.stl"]] == before[keys["block.stl"]]  # on no plate
    assert after[keys["ring.stl"]] == before[keys["ring.stl"]]  # plate 1's origin does not move
    shift = plate_origin(2, 5, 256, 256) - plate_origin(2, 3, 256, 256)
    disc_before, disc_after = (list(map(float, t[keys["disc.stl"]].split())) for t in (before, after))
    assert disc_after[:9] == disc_before[:9] and disc_after[11] == disc_before[11]
    assert disc_after[9:11] == pytest.approx([disc_before[9] + shift[0], disc_before[10] + shift[1]])


def test_trailing_empty_plates_are_dropped(layouts, tmp_path):
    p = load(layouts[0][0])  # 3 plates: bar alone on plate 2, disc alone on plate 3
    keys = {x.name: x.key for x in p.parts}
    moves = [Placement(keys["bar.stl"], 0, 0, 100, 40), Placement(keys["disc.stl"], 0, 0, 60, 170)]
    assert save(p, moves, tmp_path / "o.3mf") == 1
    q = load(tmp_path / "o.3mf")
    assert q.plate_count == 1 and {x.plate for x in q.parts} == {0}
    cfg = dict(entries(tmp_path / "o.3mf"))[MODEL_SETTINGS].decode()
    assert re.findall(r'plater_id" value="(\d+)"', cfg) == ["1"]


def test_a_dropped_plate_takes_the_later_plates_up_with_their_settings(layouts, tmp_path):
    # 3 plates: bar alone on plate 2, disc alone on plate 3. Plate 2 goes: Bambu Studio's command line refuses to
    # slice a project with an empty plate, and plate 3 keeps its name, tower spot and pause as it becomes plate 2.
    src = tmp_path / "named.3mf"
    with zipfile.ZipFile(layouts[0][0]) as zin, zipfile.ZipFile(src, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info)
            if info.filename == MODEL_SETTINGS:
                i = data.index(b'"plater_id" value="3"')
                data = data[:i] + data[i:].replace(b'"plater_name" value=""', b'"plater_name" value="third"', 1)
            zout.writestr(info, data)
        pauses = "".join(f'<plate>\n<plate_info id="{k}"/>\n<layer top_z="{k}"/>\n</plate>\n' for k in (2, 3))
        zout.writestr(CUSTOM_GCODE, f"<custom_gcodes_per_layer>\n{pauses}</custom_gcodes_per_layer>\n")
    p = load(src)
    p = replace(p, settings=p.settings | {"wipe_tower_x": ["15", "30", "45"], "wipe_tower_y": ["200", "210", "220"]})
    keys = {x.name: x.key for x in p.parts}
    disc = next(x for x in p.parts if x.name == "disc.stl")
    with pytest.raises(ValueError, match="is still on it"):
        save(p, [], tmp_path / "o.3mf", dropped=[1])
    assert save(p, [Placement(keys["bar.stl"], 0, 0, 100, 40)], tmp_path / "o.3mf", dropped=[1]) == 2
    q = load(tmp_path / "o.3mf")
    moved = next(x for x in q.parts if x.name == "disc.stl")
    assert moved.plate == 1 and moved.footprint.symmetric_difference(disc.footprint).area < 1e-3
    assert [kv["plater_id"] for kv in q.plate_settings] == ["1", "2"] and q.plate_settings[1]["plater_name"] == "third"
    assert (q.settings["wipe_tower_x"], q.settings["wipe_tower_y"]) == (["15", "45"], ["200", "220"])
    gcode = dict(entries(tmp_path / "o.3mf"))[CUSTOM_GCODE].decode()
    assert re.findall(r'id="(\d)"/>\n<layer top_z="(\d)"', gcode) == [("2", "3")]  # plate 3's pause, on plate 2


def test_paint_codes():
    from plateful.threemf import _paint_states

    assert [_paint_states(c) for c in ("4", "8", "0C", "1C")] == [{1}, {2}, {3}, {4}]


def rewrite(src, dst, **edits):
    """Copy a project, passing the text of the entries named in `edits` (MODEL="model", MODEL_SETTINGS="settings",
    PROJECT_SETTINGS="project") through the given functions."""
    names = {"model": MODEL, "settings": MODEL_SETTINGS, "project": PROJECT_SETTINGS}
    fns = {names[k]: f for k, f in edits.items()}
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info)
            zout.writestr(info, fns[info.filename](data.decode()) if info.filename in fns else data)
    return dst


def test_missing_printer_profile(tmp_path):
    src = rewrite(X1C, tmp_path / "no-bed.3mf", project=lambda _: "{}")
    with pytest.raises(ValueError, match="Select a printer"):
        load(src)


def set_item_transform(model, index, transform):
    tag = list(re.finditer(r"<item\b[^>]*>", model))[index]
    return (
        model[: tag.start()]
        + re.sub(r'transform="[^"]*"', f'transform="{transform}"', tag.group())
        + model[tag.end() :]
    )


def test_refuses_when_a_new_plate_opens_under_an_off_plate_item(layouts, tmp_path):
    step1 = layouts[0][0]  # 3 plates in 2 columns; with 5 plates (3 columns) plate 5 sits at (307.2, -307.2)
    keys = {x.name: x.key for x in load(step1).parts}
    parked = rewrite(
        step1, tmp_path / "parked.3mf",
        model=lambda m: set_item_transform(m, keys["block.stl"], "1 0 0 0 1 0 0 0 1 407.2 -207.2 0"),
    )  # fmt: skip
    p = load(parked)
    assert "block.stl" not in {x.name for x in p.parts}
    with pytest.raises(ValueError, match=r"block\.stl"):
        save(p, [Placement(keys["l.stl"], 4, 0, 0, 0)], tmp_path / "o.3mf")
    assert not (tmp_path / "o.3mf").exists()


def test_a_modifier_with_its_own_filament_counts(tmp_path):
    # The volume a modifier covers prints with the modifier's filament, so the plate needs a prime tower:
    # Bambu Studio refused a packed plate whose "one filament" parts sat on the tower's spot.
    two = tmp_path / "modifier.3mf"
    part = b'<part id="99" subtype="modifier_part"><metadata key="extruder" value="2"/></part>\n  </object>'
    with zipfile.ZipFile(X1C) as zin, zipfile.ZipFile(two, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info)
            if info.filename == MODEL_SETTINGS:
                data = data.replace(b"</object>", part, 1)  # the first object is bar.stl
            if info.filename == MODEL:
                component = re.search(rb"[ \t]*<component [^>]*/>\r?\n", data).group()
                data = data.replace(component, component * 2, 1)  # the modifier's mesh: bar.stl's own, again
            zout.writestr(info, data)
    before, after = load(X1C).parts, load(two).parts
    assert [p.filaments for p in after] == [p.filaments | {2} if p.name == "bar.stl" else p.filaments for p in before]
    assert all(p.footprint.equals(q.footprint) for p, q in zip(before, after, strict=True))


def test_settings_edits_keep_other_lines_byte_for_byte():
    text = '{\r\n    "a": "1",\r\n    "c": [\r\n        "x"\r\n    ],\r\n    "e": "5"\r\n}\r\n'
    out = _edit_settings(text, {"c": ["y", "z"], "b": [], "e": None, "f": "6"})
    assert (
        out
        == '{\r\n    "a": "1",\r\n    "b": [],\r\n    "c": [\r\n        "y",\r\n        "z"\r\n    ],\r\n    "f": "6"\r\n}\r\n'
    )
    text = '{\n    "b": "1",\n    "d": "2",\n    "f": "3"\n}\n'  # a first and a middle key; two inserts at one spot
    out = _edit_settings(text, {"d": None, "a": "0", "e": "y", "c": "x", "b": "9"})
    assert out == '{\n    "a": "0",\n    "b": "9",\n    "c": "x",\n    "e": "y",\n    "f": "3"\n}\n'


@pytest.mark.parametrize("separator", [": ", ":"])
def test_orca_settings_keep_tab_indentation_and_nested_keys(separator):
    data = {"name": "test", "other": {"wipe_tower_x": "40"}, "wipe_tower_x": ["1", "2"]}
    text = json.dumps(data, indent="\t", separators=(",", separator))
    assert _edit_settings(text, {"wipe_tower_x": ["1"]}) == text.replace(',\n\t\t"2"', "")


def test_plate_edits_write_the_value_literally():
    cfg = '<config>\n  <plate>\n    <metadata key="print_sequence" value="by object"/>\n  </plate>\n</config>\n'
    out = _edit_plates(cfg, {0: {"print_sequence": r'a "b" & \1'}})
    assert r'<metadata key="print_sequence" value="a &quot;b&quot; &amp; \1"/>' in out


def edited(tmp_path, changes, name="edited.3mf"):
    """The X1C fixture with bytes replaced: {entry: [(old, new), ..]}, or None to leave the entry out."""
    out = tmp_path / name
    with zipfile.ZipFile(out, "w") as z:
        for entry, data in entries(X1C):
            if (pairs := changes.get(entry, ())) is None:
                continue
            for old, new in pairs:
                assert old in data
                data = data.replace(old, new)
            z.writestr(entry, data)
    return out


OBJECT = "3D/Objects/object_1.model"


@pytest.mark.parametrize(
    "changes",
    [
        {MODEL: [(b"</model>", b"")]},
        {MODEL_SETTINGS: [(b"</config>", b"")]},
        {MODEL_SETTINGS: [(b"bar.stl", b"\xff")]},
        {PROJECT_SETTINGS: [(b"{", b"[")]},
        {OBJECT: None},
        {OBJECT: [(b'v1="0"', b'v1="99"')]},
        {OBJECT: [(b"<vertices>", b'<vertices><vertex x="nan" y="0" z="0"/>')]},
        {MODEL: [(b"1 0 0 0 1 0 0 0 1 0 0 0", b"1 0 0")]},
        {MODEL: [(b'unit="millimeter"', b'unit="inch"')]},
        {PROJECT_SETTINGS: [(b'"wipe_tower_x"', b'"other"')]},
    ],
)
def test_damaged_projects_raise_value_error(tmp_path, changes):
    with pytest.raises(ValueError):
        load(edited(tmp_path, changes))


def test_damage_the_loader_does_not_read_is_reported_on_save(tmp_path):
    src = edited(tmp_path, {})
    data = src.read_bytes()
    at = data.index(b"IDAT")  # a thumbnail, stored uncompressed
    src.write_bytes(data[:at] + b"X" + data[at + 1 :])
    with pytest.raises(ValueError, match="damaged"):
        save(load(src), [], tmp_path / "out.3mf")
    assert not (tmp_path / "out.3mf").exists()


@pytest.mark.parametrize("quoted", [b"transform='%s'", b'transform = "%s"'])
def test_other_attribute_spelling_still_moves_the_part(tmp_path, quoted):
    same = b"1 0 0 0 1 0 0 0 1 0 0 0"
    p = load(edited(tmp_path, {MODEL: [(b'transform="%s" printable' % same, quoted % same + b" printable")]}))
    save(p, [Placement(p.parts[0].key, 0, 0, 30, 40)], tmp_path / "out.3mf")
    q = load(tmp_path / "out.3mf")
    assert q.parts[0].footprint.bounds[:2] == pytest.approx((30, 40))


def test_printable_false_is_an_unprintable_part(tmp_path):
    p = load(edited(tmp_path, {MODEL: [(b'printable="1"', b'printable="false"')]}))
    assert not p.parts and p.fixed == {0}


def test_bed_centred_on_zero(tmp_path):
    """OrcaSlicer's delta printers: printable_area and prime tower run from -128 to 128."""
    s = json.loads(dict(entries(X1C))[PROJECT_SETTINGS])
    s |= {"printable_area": ["-128x-128", "128x-128", "128x128", "-128x128"], "bed_exclude_area": ["0x0"]}
    s |= {"wipe_tower_x": ["-100"], "wipe_tower_y": ["50"]}
    old = dict(entries(X1C))[PROJECT_SETTINGS]
    identity, moved = b"1 0 0 0 1 0 0 0 1 0 0 0", b"1 0 0 0 1 0 0 0 1 -100 -90 0"
    src = edited(tmp_path, {PROJECT_SETTINGS: [(old, json.dumps(s, indent=4).encode())], MODEL: [(identity, moved)]})
    p = load(src)
    assert {x.plate for x in p.parts} == {0} and p.parts[0].footprint.bounds[:2] == pytest.approx((28, 38))
    plate = plate_from_settings(p.settings)
    assert plate.usable.bounds == (0, 0, 256, 256)
    assert prime_tower_keep_out(p.settings, 0).bounds == (25, 175, 66, 216)
    save(p, [Placement(p.parts[0].key, 1, 90, 200, 10)], tmp_path / "out.3mf")
    q = load(tmp_path / "out.3mf")
    want = placed(p.parts[0], Placement(0, 1, 90, 200, 10))
    assert q.parts[0].plate == 1 and q.parts[0].footprint.symmetric_difference(want).area < 1e-3
    for a, b in zip(p.parts[1:], q.parts[1:]):
        assert b.plate == 0 and a.footprint.symmetric_difference(b.footprint).area < 1e-3
