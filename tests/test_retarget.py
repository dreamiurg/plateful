import json
import zipfile
from dataclasses import replace

import pytest
from test_threemf import X1C, _have_bambu, entries, rewrite, set_item_transform

from plateful.cli import main
from plateful.retarget import find, retarget
from plateful.threemf import PROJECT_SETTINGS, _edit_plates, _edit_settings, load

H2D = X1C.with_name("h2d.3mf")


def settings(path):
    with zipfile.ZipFile(path) as z:
        return json.loads(z.read(PROJECT_SETTINGS))


def pack(src, out, *flags):
    return main([str(src), "-o", str(out), "--algo", "greedy", "--time", "1", *flags])


def test_move_rewrites_printer_and_process_and_keeps_filaments(tmp_path):
    assert pack(X1C, tmp_path / "out.3mf", "--printer", "A1 mini") == 0
    before, after = settings(X1C), settings(tmp_path / "out.3mf")
    _, a1m = find("a1m")
    assert after["printer_model"] == "Bambu Lab A1 mini"
    assert {k: after[k] for k in a1m["machine"]} == a1m["machine"]  # every printer setting is the A1 mini's
    assert (after["printable_area"], after["bed_exclude_area"]) == (["0x0", "180x0", "180x180", "0x180"], [])
    assert after["print_settings_id"] == "0.20mm Standard @BBL A1M"
    assert after["filament_settings_id"] == before["filament_settings_id"]
    q = load(tmp_path / "out.3mf")
    assert q.plate_size == (180, 180) and {p.name for p in q.parts} == {p.name for p in load(X1C).parts}
    for p in q.parts:  # placed on the A1 mini's bed, not the X1C's
        x0, y0, x1, y1 = p.footprint.bounds
        assert x0 >= 0 and y0 >= 0 and x1 <= 180 and y1 <= 180, p.name


def test_move_to_two_nozzles_sets_nozzle_state_and_per_nozzle_flushing(tmp_path):
    assert pack(X1C, tmp_path / "out.3mf", "--printer", "h2d") == 0
    after = settings(tmp_path / "out.3mf")
    assert after["extruder_nozzle_stats"] == ["Standard#1", "Standard#1"]
    assert after["flush_multiplier"] == ["1", "1"] and after["flush_volumes_matrix"] == ["0", "0"]
    assert pack(H2D, tmp_path / "back.3mf", "--printer", "x1c") == 0
    back = settings(tmp_path / "back.3mf")
    assert back["extruder_nozzle_stats"] == [] and "extruder_nozzle_stats_new" not in back
    assert back["extruder_printable_area"] == []


def test_changed_process_settings_follow_the_nozzle_variants():
    p = load(X1C)  # X1C: one nozzle, Standard and High Flow variants
    assert p.settings["print_extruder_variant"] == ["Direct Drive Standard", "Direct Drive High Flow"]
    p = replace(p, settings=p.settings | {"outer_wall_speed": ["123", "456"], "wall_loops": "5",
                                          "different_settings_to_system": ["outer_wall_speed;wall_loops", "", ""]})  # fmt: skip
    a1m = retarget(p, "a1m").settings  # Standard only
    assert (a1m["outer_wall_speed"], a1m["wall_loops"]) == (["123"], "5")
    h2d = retarget(p, "h2d").settings  # per nozzle: the X1C's value where it has that variant, else the H2D's own
    own = find("h2d")[1]["processes"]["0.20mm Standard"]["outer_wall_speed"]
    expect = {"Direct Drive Standard": "123", "Direct Drive High Flow": "456"}
    assert h2d["outer_wall_speed"] == [expect.get(v, o) for v, o in zip(h2d["print_extruder_variant"], own)]
    assert h2d["different_settings_to_system"] == ["outer_wall_speed;wall_loops", "", ""]


def test_refuses_a_part_too_big_or_too_tall_for_the_target(tmp_path, capsys):
    block = next(p.key for p in load(X1C).parts if p.name == "block.stl")
    for name, printer, transform, why in [
        ("wide", "a1m", f"{200 / 12} 0 0 0 {200 / 12} 0 0 0 1 100 100 2", "does not fit"),  # 200 mm on a 180 mm bed
        ("tall", "a1m", "1 0 0 0 1 0 0 0 50 100 100 0", "200 mm tall"),  # 4 mm prism scaled to 200 mm
        # 322 mm: under the H2D's 325 mm, over its left nozzle's 320 mm
        ("nozzle", "h2d", "1 0 0 0 1 0 0 0 80.5 100 100 0", "up to 320 mm with every nozzle"),
    ]:
        src = rewrite(X1C, tmp_path / f"{name}.3mf", model=lambda m: set_item_transform(m, block, transform))  # noqa: B023 - called now
        assert pack(src, tmp_path / f"{name}.out.3mf", "--printer", printer) == 1
        err = capsys.readouterr().err
        assert "block.stl" in err and why in err
        assert not (tmp_path / f"{name}.out.3mf").exists()


def test_same_printer_changes_nothing(tmp_path):
    assert pack(X1C, tmp_path / "plain.3mf") == 0
    assert pack(X1C, tmp_path / "same.3mf", "--printer", "X1 Carbon") == 0
    assert entries(tmp_path / "same.3mf") == entries(tmp_path / "plain.3mf")
    assert settings(tmp_path / "same.3mf") == settings(X1C)


def test_by_layer_switches_the_project_and_its_plates(tmp_path, capsys):
    def by_object(text):
        return text.replace('"print_sequence": "by layer"', '"print_sequence": "by object"')

    def plate_by_object(cfg):
        return cfg.replace('<metadata key="locked" value="false"/>', '<metadata key="locked" value="false"/>\n'
                           '    <metadata key="print_sequence" value="by object"/>', 1)  # fmt: skip

    src = rewrite(X1C, tmp_path / "obj.3mf", project=by_object, settings=plate_by_object)
    assert pack(src, tmp_path / "refused.3mf") == 1  # unchanged default: refused, and the message offers the switch
    assert "--by-layer" in capsys.readouterr().err
    assert pack(src, tmp_path / "out.3mf", "--by-layer") == 0
    q = load(tmp_path / "out.3mf")
    assert q.settings["print_sequence"] == "by layer"
    assert [kv.get("print_sequence") for kv in q.plate_settings] == ["by layer"]
    assert settings(src) == settings(tmp_path / "out.3mf") | {"print_sequence": "by object"}  # nothing else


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


@pytest.mark.skipif(not _have_bambu(), reason="Bambu Studio not installed")
@pytest.mark.parametrize("src, printer", [(X1C, "a1m"), (X1C, "h2d"), (H2D, "x1c"), (X1C, "h2c"), (X1C, "h3c")])
def test_moved_output_slices_in_bambu_for_the_target(src, printer, tmp_path):
    assert pack(src, tmp_path / "out.3mf", "--printer", printer, "--verify") == 0
