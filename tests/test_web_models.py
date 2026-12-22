"""The worker's geometry path, from untouched input files to slicer-independent plate downloads."""

import zipfile
from pathlib import Path

import numpy as np
import pytest
from make_fixtures import HEIGHT, SHAPES, prism, write_stl

from plateful.footprint import silhouette
from plateful.meshes import read_meshes


@pytest.fixture
def web(monkeypatch):
    monkeypatch.syspath_prepend(Path(__file__).parents[1] / "web")
    import plateful_web

    return plateful_web


def stl(tmp_path, name):
    path = tmp_path / f"{name}.stl"
    write_stl(path, prism(SHAPES[name]) + (100, -80, -7))
    return str(path)


def test_sets_keep_preview_order_and_poses_in_export(tmp_path, web):
    previews, progress = [], []
    paths = [stl(tmp_path, name) for name in ("block", "bar")]
    models = web.load_models(paths, lambda *args: progress.append(args), previews.append)
    info = web.describe_models(models)
    assert progress == [(1, 2), (2, 2)]
    assert info["geometry"] and info["printer_id"] is None and info["model_s"] is None
    scene = info["scene"]
    assert scene["w"] == scene["d"] > 60
    centre = scene["w"] / 2
    assert scene["before"]["poses"] == [[0, centre, centre, 0], [1, centre, centre, 0]]
    assert all(usage is None and not excluded for _, _, usage, excluded in scene["before"]["plates"])
    out = tmp_path / "packed.3mf"
    result = web.pack_models(models, str(out), "greedy", 0, 2, "custom", 56, 80, 100, "3mf", copies=2)
    assert result["ext"] == "3mf" and result["plates"] == 1
    with pytest.raises(ValueError, match=r"^GEOMETRY_ONLY$"):
        web.load_project(str(out))
    saved = read_meshes([out])
    assert len(saved) == len(result["after"]["poses"]) == 4
    assert [m.name for m in saved] == [m.name for m, _ in models] * 2
    shapes = []
    for mesh, (xyz, indices), (plate, x, y, angle) in zip(saved, previews * 2, result["after"]["poses"]):
        assert plate == 0 and xyz.dtype == np.float32 and indices.dtype == np.uint32
        assert (mesh.vertices[:, 2].min(), mesh.vertices[:, 2].max()) == (0, HEIGHT)
        shape = silhouette(mesh.vertices, mesh.faces, np.eye(4))
        phi = np.radians(angle)
        matrix = np.eye(4)
        matrix[:2, :2] = [[np.cos(phi), -np.sin(phi)], [np.sin(phi), np.cos(phi)]]
        matrix[:2, 3] = (x, y)
        preview = silhouette(xyz.reshape(-1, 3), indices.reshape(-1, 3), matrix)
        assert shape.hausdorff_distance(preview) < 0.01
        assert all(shape.distance(other) >= 1.999 for other in shapes)
        shapes.append(shape)


@pytest.mark.parametrize("fmt", ["stl", "3mf"])
def test_multi_plate_zip_is_one_file_per_bed(tmp_path, web, fmt):
    models = web.load_models([stl(tmp_path, "disc")])
    out = tmp_path / "plates.zip"
    result = web.pack_models(models, str(out), "auto", 10, 2, "round", 40, 0, 100, fmt, copies=2)
    assert result["ext"] == "zip" and result["plates"] == 2
    assert [p[0] for p in result["after"]["poses"]] == [0, 1]
    with zipfile.ZipFile(out) as archive:
        assert archive.namelist() == [f"plate-01.{fmt}", f"plate-02.{fmt}"]
        for name in archive.namelist():
            assert archive.getinfo(name).date_time == (1980, 1, 1, 0, 0, 0)
            dest = tmp_path / name
            dest.write_bytes(archive.read(name))
            if fmt == "3mf":
                with zipfile.ZipFile(dest) as model:
                    assert all(info.date_time == archive.getinfo(name).date_time for info in model.infolist())
            [disc] = read_meshes([dest])
            assert silhouette(disc.vertices, disc.faces, np.eye(4)).area == pytest.approx(SHAPES["disc"].area, rel=1e-5)


def test_bad_copies_and_overheight_do_not_write(tmp_path, web):
    models = web.load_models([stl(tmp_path, "block")])
    out = tmp_path / "bad.3mf"
    for copies, error in [(0, "copies"), (101, "copies"), (1, "tall")]:
        with pytest.raises(ValueError, match=error):
            web.pack_models(models, str(out), "greedy", 0, 2, "custom", 100, 100, HEIGHT - 1, "3mf", copies)
    assert not out.exists()


@pytest.mark.parametrize("entry", ["model_settings", "project_settings"])
def test_partial_project_never_falls_back_to_geometry(tmp_path, web, entry):
    src = tmp_path / "incomplete.3mf"
    with zipfile.ZipFile(src, "w") as archive:
        archive.writestr("3D/3dmodel.model", "<model/>")
        archive.writestr(f"Metadata/{entry}.config", "")
    with pytest.raises(ValueError, match="not a Bambu Studio project"):
        web.load_project(str(src))


@pytest.mark.parametrize("span", [(200, 210), (-15, 15)])
def test_vertical_face_outside_outline_or_across_hole_is_rejected(tmp_path, web, span):
    src = tmp_path / "fin.stl"
    start, end = span
    wall = [[[start, 0, 0], [end, 0, 0], [end, 0, HEIGHT]]]
    write_stl(src, np.concatenate([prism(SHAPES["ring"]), wall]))
    with pytest.raises(ValueError, match=r"outside.*outline"):
        web.load_models([str(src)])


def test_large_copy_batch_is_rejected_before_allocating_plate_grids(tmp_path, web, monkeypatch):
    src = tmp_path / "slab.stl"
    write_stl(src, prism(SHAPES["block"]) * (40, 40, 1))
    models = web.load_models([str(src)])
    monkeypatch.setattr(web, "pack_parts", lambda *a, **kw: pytest.fail("allocated packing grids"))
    with pytest.raises(ValueError, match="fewer copies"):
        web.pack_models(models, str(tmp_path / "out"), "greedy", 0, 2, "custom", 500, 500, 100, "3mf", 100)


def test_single_3mf_bounds_archive_before_project_detection(tmp_path, web, monkeypatch):
    src = tmp_path / "large.3mf"
    with zipfile.ZipFile(src, "w") as archive:
        for i in range(4097):
            archive.writestr(str(i), b"")
    monkeypatch.setattr(zipfile, "ZipFile", lambda *a, **kw: pytest.fail("opened oversized archive"))
    with pytest.raises(ValueError, match="Oversized"):
        web.load_project(str(src))


def test_browser_bounds_uncompressed_project_before_reading(tmp_path, web, monkeypatch):
    src = tmp_path / "oversize.3mf"
    with zipfile.ZipFile(src, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("Metadata/project_settings.config", "{}")
        archive.writestr("3D/3dmodel.model", " " * 4096)
    monkeypatch.setattr(web, "MAX_PROJECT_BYTES", 4096)
    with pytest.raises(ValueError, match="uncompressed"):
        web.load_project(str(src))
