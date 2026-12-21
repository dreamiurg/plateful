"""Geometry imports and exports are independent of the desktop slicer executables."""

import struct
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np
import pytest

from plateful.meshes import Mesh, read_meshes, write_plate

CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
TRIANGLE = """<mesh><vertices>
<vertex y="0" x="0" z="0"/><vertex x="2" y="0" z="0"/><vertex x="0" y="1" z="0"/>
</vertices><triangles><triangle v1="0" v2="1" v3="2"/></triangles></mesh>"""


def project(tmp_path, objects, build='<item objectid="1"/>', **files):
    path = tmp_path / "model.3mf"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(
            "3D/3dmodel.model",
            f'<model xmlns="{CORE}" unit="inch"><resources>{objects}</resources><build>{build}</build></model>',
        )
        for name, data in files.items():
            z.writestr(name, data)
    return path


def test_nested_instances_keep_volumes_together_and_mirrors_face_out(tmp_path):
    path = project(
        tmp_path,
        f"""
        <object id="1">{TRIANGLE}</object>
        <object id="2" name="pair"><components>
        <component objectid="1"/><component objectid="1" transform="-1 0 0 0 1 0 0 0 1 4 0 0"/>
        </components></object>""",
        """
        <item objectid="2" transform="0 1 0 -1 0 0 0 0 1 0 0 2"/>
        <item objectid="1" printable="0"/><item objectid="2"/>""",
    )
    a, b = read_meshes([path])
    assert a.name == b.name == "pair"
    np.testing.assert_allclose(a.vertices[[0, 1, 3]], np.array([[0, 0, 2], [0, 2, 2], [0, 4, 2]]) * 25.4)
    np.testing.assert_allclose(b.vertices[1], [50.8, 0, 0])
    for p in a, b:
        tri = p.vertices[p.faces]
        assert len(tri) == 2 and (np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])[:, 2] > 0).all()


def test_stl_to_3mf_and_binary_stl_roundtrip(tmp_path):
    src = tmp_path / "a & b.STL"
    src.write_text("""solid shape
 facet normal 0 0 1
    outer loop
    vertex 1.0 2e0 3
    vertex 4 2 3
    vertex 1 5 3
    endloop
 endfacet
endsolid shape
""")
    (a,) = read_meshes([src])
    b = Mesh('two "Ø"', a.vertices + 7, a.faces)
    mf = tmp_path / "packed.3mf"
    mf.write_bytes(write_plate([a, b], "3mf"))
    with zipfile.ZipFile(mf) as z:
        assert ET.fromstring(z.read("_rels/.rels"))[0].get("Target") == "/3D/3dmodel.model"
        assert "[Content_Types].xml" in z.namelist()
    first, second = read_meshes([mf])
    assert (first.name, second.name) == ("a & b", b.name)
    np.testing.assert_array_equal(second.vertices, b.vertices)
    data = write_plate([a, b], "stl")
    assert len(data) == 184 and struct.unpack_from("<I3f", data, 80) == (2, 0, 0, 1)
    binary = tmp_path / "binary.stl"
    binary.write_bytes(b"solid" + data[5:])
    original, combined = read_meshes([src, binary])
    np.testing.assert_array_equal(
        combined.vertices[combined.faces], np.vstack([original.vertices[original.faces], b.vertices[b.faces]])
    )
    binary.write_bytes(data[:-1])
    with pytest.raises(ValueError):
        read_meshes([binary])


@pytest.mark.parametrize(
    "content",
    [
        '<components><component objectid="1"/></components>',
        '<components><component objectid="42"/></components>',
        TRIANGLE * 2,
        TRIANGLE.replace("<triangles>", "<triangles><unsupported/>"),
        TRIANGLE + '<cura:setting xmlns:cura="urn:cura" key="support_mesh">True</cura:setting>',
        TRIANGLE.replace('v3="2"', 'v3="7"'),
        TRIANGLE.replace('x="2"', 'x="NaN"'),
        TRIANGLE.replace('x="2"', 'x="0"'),
    ],
)
def test_bad_geometry_is_not_partially_imported(tmp_path, content):
    src = project(tmp_path, f'<object id="1">{content}</object>')
    with pytest.raises(ValueError):
        read_meshes([src])


def test_foreign_or_modified_geometry_is_not_flattened(tmp_path):
    modifier = '<config><object><volume><metadata key="volume_type" value="NegativeVolume"/></volume></object></config>'
    for extra in ({"../escape.model": "bad"}, {"Metadata/Slic3r_PE_model.config": modifier}):
        with pytest.raises(ValueError):
            read_meshes([project(tmp_path, f'<object id="1">{TRIANGLE}</object>', **extra)])


def test_coincident_vertices_and_orphans_do_not_change_bounds(tmp_path):
    noisy = TRIANGLE.replace("</vertices>", '<vertex x="2" y="0" z="0"/><vertex x="0" y="0" z="-1000"/></vertices>')
    noisy = noisy.replace("</triangles>", '<triangle v1="0" v2="1" v3="3"/></triangles>')
    (mesh,) = read_meshes([project(tmp_path, f'<object id="1">{noisy}</object>')])
    assert len(mesh.vertices) == 3 and len(mesh.faces) == 1
    assert mesh.vertices[:, 2].min() == 0


def test_limits_count_built_instances_not_only_resources(tmp_path):
    src = project(tmp_path, f'<object id="1">{TRIANGLE}</object>', '<item objectid="1"/>' * 1001)
    with pytest.raises(ValueError, match="Too much geometry"):
        read_meshes([src])


def test_xml_entities_are_forbidden(tmp_path):
    src = tmp_path / "entity.3mf"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("3D/3dmodel.model", '<!DOCTYPE model [<!ENTITY x "foo">]><model/>')
    with pytest.raises(ValueError, match="document types"):
        read_meshes([src])


def test_bambu_production_components():
    meshes = read_meshes([Path(__file__).parent / "fixtures/x1c.3mf"])
    assert len(meshes) == 5


def test_stl_welds_shared_edges_before_3mf_export(tmp_path):
    src = tmp_path / "two.stl"
    v = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]])
    f = np.array([[0, 1, 2], [0, 2, 3]])
    src.write_bytes(write_plate([Mesh("two", v, f)], "stl"))
    (mesh,) = read_meshes([src])
    assert len(mesh.vertices) == 4
    np.testing.assert_array_equal(mesh.vertices[mesh.faces], v[f])
