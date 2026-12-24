import json
import shutil
import zipfile
from dataclasses import replace

import pytest
from test_threemf import STEP1, X1C, _have_bambu, rewrite, set_item_transform

from plateful.cli import main, pack_project
from plateful.model import Placement
from plateful.pack import validate
from plateful.printer import plate_from_settings
from plateful.threemf import PROJECT_SETTINGS, load, save

H2D = X1C.with_name("h2d.3mf")


@pytest.fixture
def spread(tmp_path):
    """The X1C fixture spread over 3 plates: plenty of room to pack it onto one."""
    p = load(X1C)
    keys = {x.name: x.key for x in p.parts}
    save(p, [Placement(keys[n], *v) for n, v in STEP1.items()], tmp_path / "spread.3mf")
    return tmp_path / "spread.3mf"


def run(spread, *flags):
    before = spread.read_bytes()
    out = spread.with_name("out.3mf")
    assert main([str(spread), "-o", str(out), *flags]) == 0
    assert spread.read_bytes() == before
    q = load(out)
    assert {x.name for x in q.parts} == {x.name for x in load(spread).parts}
    assert q.plate_count == 1 and {x.plate for x in q.parts} == {0}
    identity = [Placement(x.key, x.plate, 0, 0, 0) for x in q.parts]
    assert validate(q.parts, identity, plate_from_settings(q.settings), 2.0) == []


def test_packs_onto_fewer_plates(spread):
    run(spread)


@pytest.mark.skipif(not _have_bambu(), reason="Bambu Studio not installed")
def test_packed_output_slices_in_bambu(spread):
    run(spread, "--verify")


def test_a_plate_with_supports_is_left_as_it_is(spread, tmp_path, capsys):
    def supports_on(cfg):  # bar.stl, alone on plate 2, prints with supports
        j = cfg.index("/>", cfg.index('<metadata key="name" value="bar.stl"/>')) + 2
        on = '<metadata key="enable_support" value="1"/><metadata key="support_type" value="tree(auto)"/>'
        return cfg[:j] + on + cfg[j:]

    src = rewrite(spread, tmp_path / "supports.3mf", settings=supports_on)
    before = {x.name: x for x in load(src).parts}
    assert main([str(src), "-o", str(tmp_path / "out.3mf")]) == 0
    after = {x.name: x for x in load(tmp_path / "out.3mf").parts}
    bar = after.pop("bar.stl")
    assert bar.plate == 1 and bar.footprint.symmetric_difference(before["bar.stl"].footprint).area < 1e-3
    assert {x.plate for x in after.values()} == {0}  # the rest packs onto plate 1, not onto the plate left alone
    captured = capsys.readouterr()
    assert "left as it is" in captured.out + captured.err


def test_a_plate_emptied_before_one_left_as_it_is_is_removed(spread, tmp_path, capsys):
    def supports_on(cfg):  # disc.stl, alone on plate 3, prints with supports
        j = cfg.index("/>", cfg.index('<metadata key="name" value="disc.stl"/>')) + 2
        return cfg[:j] + '<metadata key="enable_support" value="1"/>' + cfg[j:]

    src = rewrite(spread, tmp_path / "supports.3mf", settings=supports_on)
    disc = next(x for x in load(src).parts if x.name == "disc.stl")
    assert main([str(src), "-o", str(tmp_path / "out.3mf")]) == 0
    q = load(tmp_path / "out.3mf")
    after = {x.name: x for x in q.parts}
    moved = after.pop("disc.stl")
    # plates 1 and 2 pack onto plate 1; plate 2, now empty, goes, and the plate left as it is becomes plate 2
    assert q.plate_count == 2 and {x.plate for x in after.values()} == {0}
    assert moved.plate == 1 and moved.footprint.symmetric_difference(disc.footprint).area < 1e-3
    out = capsys.readouterr().out
    assert "plate 2: filament 1, 1 part, left as it is" in out and "1 plate had nothing left on it" in out


def test_filament_groups_never_share_a_plate(spread, tmp_path):
    def two_filaments(cfg):  # bar.stl and disc.stl print with filament 2
        for name in ("bar.stl", "disc.stl"):
            i = cfg.index(f'<metadata key="name" value="{name}"/>')
            cfg = cfg[:i] + cfg[i:].replace('key="extruder" value="1"', 'key="extruder" value="2"', 1)
        return cfg

    src = rewrite(spread, tmp_path / "two.3mf", settings=two_filaments)
    assert main([str(src), "-o", str(tmp_path / "out.3mf")]) == 0
    plates = {}
    for x in load(tmp_path / "out.3mf").parts:
        plates.setdefault(x.filaments, set()).add(x.plate)
    assert set(plates) == {frozenset({1}), frozenset({2})}
    assert not plates[frozenset({1})] & plates[frozenset({2})]


def test_parts_with_another_layer_height_keep_off_a_prime_tower_plate():
    # Bambu Studio refuses a plate with a prime tower whose objects have different layer heights
    p = load(X1C)
    own = p.parts[0].key
    p = replace(
        p,
        settings=p.settings | {"enable_prime_tower": "1"},
        object_settings=p.object_settings | {own: p.object_settings[own] | {"layer_height": "0.12"}},
    )
    packing = pack_project(p, clearance=2.0, rotation_step=15.0, seed=0)
    plate = {q.key: q.plate for q in packing.placements}
    assert all((plate[k] == plate[own]) == (k == own) for k in plate)


def test_a_result_with_more_plates_keeps_the_projects_own_layout(spread, tmp_path, capsys):
    def two_filaments(cfg):  # one plate, two filaments: packing gives each filament a plate, one more than before
        i = cfg.index('<metadata key="name" value="bar.stl"/>')
        return cfg[:i] + cfg[i:].replace('key="extruder" value="1"', 'key="extruder" value="2"', 1)

    run(spread)  # a sound one-plate layout to start from: the fixture's own has parts off the bed
    src = rewrite(spread.with_name("out.3mf"), tmp_path / "two.3mf", settings=two_filaments)
    before = {x.name: x for x in load(src).parts}
    capsys.readouterr()
    assert main([str(src), "-o", str(tmp_path / "kept.3mf")]) == 0
    after = load(tmp_path / "kept.3mf")
    assert after.plate_count == 1
    assert all(x.footprint.symmetric_difference(before[x.name].footprint).area < 1e-3 for x in after.parts)
    assert "left as it is" in capsys.readouterr().out
    # a wider gap is the user's own choice, so then the extra plate is the answer
    assert main([str(src), "-o", str(tmp_path / "wide.3mf"), "--clearance", "3"]) == 0
    assert load(tmp_path / "wide.3mf").plate_count == 2


def test_a_project_with_variable_layer_height_keeps_its_layout(spread, tmp_path, capsys):
    # Bambu Studio refuses a prime tower plate whose objects differ in variable layer height
    src = tmp_path / "variable.3mf"
    shutil.copy(spread, src)
    with zipfile.ZipFile(src, "a") as z:
        z.writestr("Metadata/layer_heights_profile.txt", "object_id=1|0.000000;0.200000;5.000000;0.120000\n")
    before = {x.name: (x.plate, x.footprint) for x in load(src).parts}
    assert main([str(src), "-o", str(tmp_path / "out.3mf")]) == 0
    after = load(tmp_path / "out.3mf")
    assert after.plate_count == 3
    assert all(
        x.plate == before[x.name][0] and x.footprint.symmetric_difference(before[x.name][1]).area < 1e-3
        for x in after.parts
    )
    assert "variable layer height" in capsys.readouterr().out


def test_a_part_that_only_just_fits_stays_where_it_is(tmp_path, capsys):
    # 0.5 mm from the plate edge, nearer than half the gap: the packer can put it nowhere, but it prints where it is
    p = load(X1C)
    block = next(x for x in p.parts if x.name == "block.stl")
    usable = plate_from_settings(p.settings).usable
    x0, y0, x1, y1 = usable.bounds
    bx0, by0, bx1, by1 = block.footprint.bounds
    sx, sy = 200 / (bx1 - bx0), (y1 - y0 - 1) / (by1 - by0)  # 200 mm wide, the bed's depth less 1 mm deep

    def at(tx, ty):
        t = f"{sx} 0 0 0 {sy} 0 0 0 1 {tx} {ty} 0"
        return rewrite(X1C, tmp_path / "tight.3mf", model=lambda m: set_item_transform(m, block.key, t))

    big = next(x for x in load(at(0, 0)).parts if x.name == "block.stl").footprint.bounds
    src = at((x0 + x1 - big[0] - big[2]) / 2, (y0 + y1 - big[1] - big[3]) / 2)
    before = next(x for x in load(src).parts if x.name == "block.stl")
    assert usable.contains(before.footprint)
    assert main([str(src), "-o", str(tmp_path / "out.3mf")]) == 0
    after = next(x for x in load(tmp_path / "out.3mf").parts if x.name == "block.stl")
    assert after.plate == before.plate and after.footprint.symmetric_difference(before.footprint).area < 1e-3
    assert "stays where it is" in capsys.readouterr().out


def test_part_too_wide_for_both_nozzles_uses_one(tmp_path, capsys):
    p = load(H2D)
    block = next(x.key for x in p.parts if x.name == "block.stl")
    s = 310 / 12  # a 310 mm block: wider than the 300 mm both nozzles reach, inside the left nozzle's 325
    src = rewrite(
        H2D, tmp_path / "wide.3mf", model=lambda m: set_item_transform(m, block, f"{s} 0 0 0 {s} 0 0 0 1 0 0 0")
    )
    assert main([str(src), "-o", str(tmp_path / "out.3mf")]) == 0
    assert "only the left nozzle's area" in capsys.readouterr().out


def test_by_layer_switches_the_project_and_its_plates(tmp_path, capsys):
    def settings(path):
        with zipfile.ZipFile(path) as z:
            return json.loads(z.read(PROJECT_SETTINGS))

    def by_object(text):
        return text.replace('"print_sequence": "by layer"', '"print_sequence": "by object"')

    def plate_by_object(cfg):
        return cfg.replace('<metadata key="locked" value="false"/>', '<metadata key="locked" value="false"/>\n'
                           '    <metadata key="print_sequence" value="by object"/>', 1)  # fmt: skip

    src = rewrite(X1C, tmp_path / "obj.3mf", project=by_object, settings=plate_by_object)
    assert (
        main([str(src), "-o", str(tmp_path / "refused.3mf")]) == 1
    )  # unchanged default: refused, and the message offers the switch
    assert "--by-layer" in capsys.readouterr().err
    assert main([str(src), "-o", str(tmp_path / "out.3mf"), "--by-layer"]) == 0
    q = load(tmp_path / "out.3mf")
    assert q.settings["print_sequence"] == "by layer"
    assert [kv.get("print_sequence") for kv in q.plate_settings] == ["by layer"]
    assert settings(src) == settings(tmp_path / "out.3mf") | {"print_sequence": "by object"}  # nothing else


def test_a_plate_with_an_unprintable_part_never_costs_a_plate(spread, tmp_path, capsys):
    one, src = tmp_path / "one.3mf", tmp_path / "in.3mf"
    assert main([str(spread), "-o", str(one)]) == 0  # all five parts on one plate
    with zipfile.ZipFile(one) as z, zipfile.ZipFile(src, "w") as out:
        for i in z.infolist():
            data = z.read(i)
            if i.filename == "3D/3dmodel.model":
                data = data.replace(b'printable="1"', b'printable="0"', 1)
            out.writestr(i, data)
    assert main([str(src), "-o", str(tmp_path / "out.3mf")]) == 0
    before, after = load(src), load(tmp_path / "out.3mf")
    assert len(before.parts) == 4 and after.plate_count == before.plate_count == 1
    assert all(a.footprint.equals_exact(b.footprint, 1e-6) for a, b in zip(after.parts, before.parts))
    assert "does not print gets no new parts" in capsys.readouterr().out
