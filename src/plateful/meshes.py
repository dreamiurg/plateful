"""Geometry-only STL and 3MF Core import/export. No slicer settings or plate layout are carried over."""

import io
import posixpath
import struct
import xml.etree.ElementTree as ET
import zipfile
import zlib
from array import array
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote
from xml.sax.saxutils import quoteattr

import numpy as np

MAX_INPUT_BYTES = 128 * 1024**2
MAX_PARTS = 1_000
MAX_TRIANGLES = 1_000_000
MAX_VERTICES = 3_000_000
_MODEL = "3D/3dmodel.model"
_CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
_C = f"{{{_CORE}}}"
_PRODUCTION = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
_REL = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"
_MM = {"micron": 0.001, "millimeter": 1, "centimeter": 10, "meter": 1000, "inch": 25.4, "foot": 304.8}
_STL = np.dtype([("normal", "<f4", 3), ("vertices", "<f4", (3, 3)), ("attr", "<u2")])


@dataclass
class Mesh:
    name: str
    vertices: np.ndarray  # millimetres, (n, 3)
    faces: np.ndarray  # indices into vertices, (m, 3)


@dataclass
class _Budget:
    """Bound both stored geometry and geometry expanded by component and build instances."""

    vertices: int = MAX_VERTICES
    triangles: int = MAX_TRIANGLES
    parts: int = MAX_PARTS
    xml: int = 256 * 1024**2
    nodes: int = 100_000
    instances: int = 100_000

    def use(self, vertices: int, triangles: int, parts: int = 0) -> None:
        self.vertices -= vertices
        self.triangles -= triangles
        self.parts -= parts
        if min(self.vertices, self.triangles, self.parts) < 0:
            raise ValueError(
                "Too much geometry. Select at most 1,000 parts, 1 million triangles and 3 million vertices"
            )


def _normals(tri: np.ndarray) -> np.ndarray:
    return np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])


def _validate(v: np.ndarray, f: np.ndarray) -> None:
    if v.ndim != 2 or v.shape[1] != 3 or f.ndim != 2 or f.shape[1] != 3 or not len(v) or not len(f):
        raise ValueError("Expected a non-empty mesh of XYZ vertices and triangles")
    if not np.issubdtype(f.dtype, np.integer) or f.min() < 0 or f.max() >= len(v):
        raise ValueError("Triangle refers to a missing vertex")
    if v.dtype.kind not in "iuf" or not np.isfinite(v).all() or v.min() < -1e9 or v.max() > 1e9:
        raise ValueError("Invalid or out-of-range coordinates")


def _faces(v: np.ndarray, f: np.ndarray, *, clean: bool = False) -> np.ndarray:
    _validate(v, f)
    valid = np.empty(len(f), dtype=bool)
    for start in range(0, len(f), 16_384):
        batch = slice(start, start + 16_384)
        valid[batch] = np.any(_normals(v[f[batch]].astype(float, copy=False)) != 0, axis=1)
    if valid.all():
        return f
    # Real 3MF exports sometimes contain coincident vertices. Such faces have no surface to preserve.
    if clean and valid.any():
        return f[valid]
    raise ValueError("A triangle has zero area")


def _lines(stream):
    while raw := stream.readline(4097):
        if len(raw) > 4096:
            raise ValueError("Invalid or overlong ASCII STL line")
        if words := raw.lower().split():
            yield words


def _ascii_stl(stream, budget: _Budget) -> np.ndarray:
    # Read whole facets. Searching for vertex lines alone silently accepts truncated or malformed solids.
    lines = _lines(stream)
    coords = array("d")
    try:
        for header in lines:
            if header[0] != b"solid":
                raise ValueError("Expected an STL solid")
            while (facet := next(lines))[0] != b"endsolid":
                if (
                    len(facet) != 5
                    or facet[:2] != [b"facet", b"normal"]
                    or not np.isfinite(list(map(float, facet[2:]))).all()
                ):
                    raise ValueError("Invalid STL facet normal")
                if next(lines) != [b"outer", b"loop"]:
                    raise ValueError("Expected an STL outer loop")
                budget.use(3, 1)
                for _ in range(3):
                    vertex = next(lines)
                    if len(vertex) != 4 or vertex[0] != b"vertex":
                        raise ValueError("Expected three STL vertices per triangle")
                    coords.extend(map(float, vertex[1:]))
                if next(lines) != [b"endloop"] or next(lines) != [b"endfacet"]:
                    raise ValueError("Incomplete STL facet")
    except StopIteration:
        raise ValueError("Truncated ASCII STL") from None
    return np.frombuffer(coords, dtype=float).reshape(-1, 3)


def _stl(path: Path, budget: _Budget) -> Mesh:
    with path.open("rb") as stream:
        header = stream.read(84)
        n = int.from_bytes(header[80:84], "little")
        # A binary header is opaque and can itself start with "solid".
        if path.stat().st_size == 84 + _STL.itemsize * n:
            budget.use(3 * n, n)
            records = np.frombuffer(stream.read(), dtype=_STL, count=n)
            if not np.isfinite(records["normal"]).all():
                raise ValueError("Invalid STL facet normal")
            vertices = np.ascontiguousarray(records["vertices"]).reshape(-1, 3)
            del records
        else:
            stream.seek(0)
            vertices = _ascii_stl(stream, budget)
    faces = np.arange(len(vertices), dtype=np.int32).reshape(-1, 3)
    _faces(vertices, faces)
    # STL repeats coordinates on every facet. Share identical vertices so adjoining faces also share
    # edges when exported as indexed 3MF geometry. Never weld across files or round coordinates.
    points, indices = np.unique(vertices, axis=0, return_inverse=True)
    return Mesh(path.stem, points.astype(float, copy=False), indices.reshape(-1, 3).astype(np.int32))


class _XML:
    """Keep the small document structure, but stream vertex and triangle data directly into numeric buffers."""

    def __init__(self, budget: _Budget):
        self.budget = budget
        self.tree = ET.TreeBuilder()
        self.stack: list[str] = []
        self.meshes: dict[ET.Element, tuple[np.ndarray, np.ndarray]] = {}
        self.extensions: dict[str, str] = {}
        self.modifier = False
        self.xyz = array("d")
        self.indices = array("i")

    def doctype(self, *_):
        raise ValueError("XML document types are not supported")

    def start_ns(self, prefix, uri):
        if not self.stack:
            self.extensions[prefix] = uri

    def data(self, text: str) -> None:
        if self.modifier:
            if len(text) > 128:
                raise ValueError("Invalid Cura modifier value")
            self.tree.data(text)

    def start(self, tag: str, attrs: dict[str, str]) -> None:
        if len(self.stack) > 64 or self.modifier:
            raise ValueError("Invalid or excessive XML nesting")
        if tag == f"{_C}vertex":
            self.budget.use(1, 0)
            if self.stack[-2:] != [f"{_C}mesh", f"{_C}vertices"]:
                raise ValueError("Vertex outside mesh vertices")
            self.xyz.extend((float(attrs["x"]), float(attrs["y"]), float(attrs["z"])))
        elif tag == f"{_C}triangle":
            self.budget.use(0, 1)
            if self.stack[-2:] != [f"{_C}mesh", f"{_C}triangles"]:
                raise ValueError("Triangle outside mesh triangles")
            self.indices.extend((int(attrs["v1"]), int(attrs["v2"]), int(attrs["v3"])))
        else:
            self.budget.nodes -= 1
            if self.budget.nodes < 0:
                raise ValueError("Too many XML elements")
            if any(len(value) > 8192 for value in attrs.values()):
                raise ValueError("3MF contains an overlong attribute")
            if tag == f"{_C}mesh":
                if tag in self.stack:
                    raise ValueError("Nested meshes are not supported")
                self.xyz = array("d")
                self.indices = array("i")
            if tag.endswith("}setting") and attrs.get("key") in (
                "support_mesh",
                "anti_overhang_mesh",
                "cutting_mesh",
                "infill_mesh",
            ):
                self.modifier = True
            self.tree.start(tag, attrs)
        self.stack.append(tag)

    def end(self, tag: str) -> None:
        self.stack.pop()
        if tag not in (f"{_C}vertex", f"{_C}triangle"):
            node = self.tree.end(tag)
            if self.modifier:
                self.modifier = False
                if (node.text or node.get("value", "")).strip().lower() not in ("false", "0"):
                    raise ValueError("This Cura project uses modifier meshes. Export only the model geometry first")
            if tag == f"{_C}mesh":
                v = np.frombuffer(self.xyz, dtype=float).reshape(-1, 3)
                f = np.frombuffer(self.indices, dtype=np.int32).reshape(-1, 3)
                if [n.tag for n in node] != [f"{_C}vertices", f"{_C}triangles"] or any(len(n) for n in node):
                    raise ValueError("Unsupported 3MF mesh structure")
                f = _faces(v, f, clean=True)
                # Unreferenced vertices can otherwise change bed contact and height.
                used = np.zeros(len(v), dtype=bool)
                used[f] = True
                if not used.all():
                    v, f = v[used], np.cumsum(used, dtype=np.int32)[f] - 1
                self.meshes[node] = v, f

    def read(self, z: zipfile.ZipFile, name: str) -> ET.Element:
        info = z.getinfo(name)
        self.budget.xml -= info.file_size
        if self.budget.xml < 0 or info.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED):
            raise ValueError("3MF XML exceeds the size limit or uses unsupported compression")
        parser = ET.XMLParser(target=self)
        with z.open(info) as stream:
            while chunk := stream.read(65536):
                parser.feed(chunk)
        parser.close()
        return self.tree.close()


def _target(name: str, parent: str = "") -> str:
    name = unquote(name)
    if not name or "\\" in name or ":" in name or ".." in name.split("/") or name.startswith("//") or len(name) > 4096:
        raise ValueError("Unsafe 3MF resource path")
    return posixpath.normpath(posixpath.join(posixpath.dirname(parent), name)).lstrip("/")


def _labels(z: zipfile.ZipFile, budget: _Budget) -> dict[str, str]:
    # Negative volumes and slicer modifiers are also triangle meshes, but must not become printable solids.
    labels = {}
    for name in ("Metadata/model_settings.config", "Metadata/Slic3r_PE_model.config"):
        if name not in z.namelist():
            continue
        config = _XML(budget).read(z, name)
        for entry in config.iter():
            key, value = entry.get("key"), entry.get("value")
            if (
                (entry.tag == "part" and entry.get("subtype", "normal_part") != "normal_part")
                or (key == "volume_type" and value != "ModelPart")
                or (key == "modifier" and value in ("1", "true"))
            ):
                raise ValueError("This project uses modifiers. Export only the model geometry first")
        for obj in config.findall("object"):
            label = obj.find("metadata[@key='name']")
            if label is not None and label.get("value"):
                labels[obj.attrib["id"]] = label.attrib["value"]
    return labels


def open_3mf(path: Path) -> zipfile.ZipFile:
    # ZipFile constructs a Python object for every entry before we can call namelist(). Bound
    # that allocation first, including on a file containing only millions of empty ZIP members.
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - 65535 - 22))
        tail = stream.read()
    end = tail.rfind(b"PK\x05\x06")
    if end < 0 or end + 22 > len(tail):
        raise ValueError("Expected a 3MF ZIP archive")
    entries, size = struct.unpack_from("<HI", tail, end + 10)
    if entries > 4096 or size > 2 * 1024**2 or tail[max(0, end - 20) : end].startswith(b"PK\x06\x07"):
        raise ValueError("Oversized or ZIP64 archives are unsupported")
    return zipfile.ZipFile(path)


def _primary(z: zipfile.ZipFile, budget: _Budget) -> str:
    names = z.namelist()
    if len(names) > 4096 or len(set(names)) != len(names):
        raise ValueError("Too many or duplicate 3MF entries")
    for name in names:
        _target(name)
        if name.startswith("/"):
            raise ValueError("Unsafe 3MF entry name")
    if "_rels/.rels" not in names:
        return _MODEL
    rels = _XML(budget).read(z, "_rels/.rels")
    roots = [r for r in rels if r.get("Type") == _REL]
    if len(roots) != 1 or roots[0].get("TargetMode", "Internal") != "Internal":
        raise ValueError("Expected one internal 3MF model")
    return _target(roots[0].attrib["Target"])


def _reference(ref: ET.Element, parent: str) -> tuple[str, str]:
    path = ref.get(f"{{{_PRODUCTION}}}path")
    return (_target(path, parent) if path is not None else parent), ref.attrib["objectid"]


def _matrix(ref: ET.Element, scale: float) -> np.ndarray:
    if "transform" not in ref.attrib:
        return np.eye(4)
    # 3MF stores a 4 x 3 row-vector transform. Only the translation has length units.
    cols = np.array(ref.attrib["transform"].split(), dtype=float).reshape(4, 3)
    m = np.eye(4)
    m[:3] = cols.T
    m[:3, 3] *= scale
    if not np.isfinite(m).all() or np.abs(m).max() > 1e9 or np.linalg.det(m[:3, :3]) == 0:
        raise ValueError("Invalid or singular 3MF transform")
    return m


@dataclass
class _Document:
    scale: float
    objects: dict[str, ET.Element]
    root: ET.Element
    meshes: dict[ET.Element, tuple[np.ndarray, np.ndarray]]


class _Archive:
    def __init__(self, z: zipfile.ZipFile, stored: _Budget, expanded: _Budget):
        self.z, self.stored, self.expanded = z, stored, expanded
        self.documents: dict[str, _Document] = {}

    def _document(self, name: str) -> _Document:
        if name not in self.documents:
            xml = _XML(self.stored)
            root = xml.read(self.z, name)
            if root.tag != f"{_C}model" or len(root.findall(f"{_C}resources")) != 1:
                raise ValueError("Expected a 3MF Core model with resources")
            for prefix in root.get("requiredextensions", "").split():
                if xml.extensions.get(prefix) not in (
                    _PRODUCTION,
                    "http://schemas.microsoft.com/3dmanufacturing/material/2015/02",
                ):
                    raise ValueError(f"Unsupported required 3MF extension: {prefix}")
            scale = _MM.get(root.get("unit", "millimeter"))
            if scale is None:
                raise ValueError("Unsupported 3MF units")
            objects = {}
            for obj in root.findall(f"{_C}resources/{_C}object"):
                oid = obj.attrib["id"]
                if not oid.isdecimal() or int(oid) <= 0 or oid in objects:
                    raise ValueError("Invalid or duplicate 3MF object id")
                objects[oid] = obj
            self.documents[name] = _Document(scale, objects, root, xml.meshes)
        return self.documents[name]

    def _expand(self, ref: ET.Element, parent: str, world: np.ndarray, ancestors: tuple):
        self.expanded.instances -= 1
        if self.expanded.instances < 0 or len(ancestors) >= 64:
            raise ValueError("Too many 3MF component instances or levels")
        world = world @ _matrix(ref, self._document(parent).scale)
        if np.abs(world).max() > 1e9:
            raise ValueError("3MF transform exceeds the supported range")
        key = _reference(ref, parent)
        name, oid = key
        if key in ancestors:
            raise ValueError("Cyclic 3MF component reference")
        doc = self._document(name)
        obj = doc.objects[oid]
        geometry = obj.findall(f"{_C}mesh") + obj.findall(f"{_C}components")
        if obj.get("type", "model") != "model" or len(geometry) != 1:
            raise ValueError("Only solid model meshes or assemblies are supported")
        node = geometry[0]
        if node.tag == f"{_C}components":
            children = node.findall(f"{_C}component")
            if not children or len(children) != len(node):
                raise ValueError("Empty or unsupported 3MF assembly")
            for child in children:
                yield from self._expand(child, name, world, (*ancestors, key))
        else:
            v, f = doc.meshes[node]
            self.expanded.use(len(v), len(f))
            xyz = v @ (world[:3, :3].T * doc.scale) + world[:3, 3]
            yield xyz, f[:, ::-1] if np.linalg.det(world[:3, :3]) < 0 else f

    def read(self, path: Path) -> list[Mesh]:
        name = _primary(self.z, self.stored)
        labels = _labels(self.z, self.stored)
        root = self._document(name).root
        builds = root.findall(f"{_C}build")
        if len(builds) != 1:
            raise ValueError("Expected one 3MF build")
        parts = []
        for ref in builds[0]:
            if ref.tag != f"{_C}item" or ref.get("printable", "1") not in ("true", "1", "false", "0"):
                raise ValueError("Unsupported 3MF build entry")
            if ref.get("printable") in ("false", "0"):
                continue
            self.expanded.use(0, 0, 1)
            vertices, faces, offset = [], [], 0
            for v, f in self._expand(ref, name, np.eye(4), ()):
                vertices.append(v)
                faces.append(f + offset)
                offset += len(v)
            source, oid = _reference(ref, name)
            obj = self._document(source).objects[oid]
            title = obj.get("name") or labels.get(oid) or ref.get("partnumber") or path.stem
            merged = Mesh(title, np.concatenate(vertices), np.concatenate(faces))
            _faces(merged.vertices, merged.faces)
            parts.append(merged)
        if not parts:
            raise ValueError("No printable 3MF items")
        return parts


def read_meshes(paths: list[Path]) -> list[Mesh]:
    """Read one mesh per STL file or printable 3MF build item, with all component transforms baked in."""
    if not paths or len(paths) > MAX_PARTS or sum(p.stat().st_size for p in paths) > MAX_INPUT_BYTES:
        raise ValueError("Select 1 to 1,000 files totalling at most 128 MiB")
    stored, expanded = _Budget(), _Budget()
    parts = []
    for path in paths:
        try:
            if path.suffix.lower() == ".stl":
                expanded.use(0, 0, 1)
                parts.append(_stl(path, expanded))
            elif path.suffix.lower() == ".3mf":
                with open_3mf(path) as z:
                    parts.extend(_Archive(z, stored, expanded).read(path))
            else:
                raise ValueError("Expected an STL or 3MF file")
        except (LookupError, OverflowError, ET.ParseError, zipfile.BadZipFile, RuntimeError, EOFError, zlib.error) as e:
            raise ValueError(f"Invalid or unsupported geometry in {path.name}: {e}") from e
    return parts


def _binary(meshes: list[Mesh]) -> bytes:
    n = sum(len(m.faces) for m in meshes)
    result = io.BytesIO(b"Plateful".ljust(80, b"\0") + struct.pack("<I", n))
    result.seek(84)
    for m in meshes:
        for start in range(0, len(m.faces), 16_384):
            tri = m.vertices[m.faces[start : start + 16_384]].astype("<f4")
            records = np.zeros(len(tri), dtype=_STL)
            normals = _normals(tri.astype(float))
            length = np.linalg.norm(normals, axis=1)
            if (length == 0).any():
                raise ValueError("A triangle has zero area at binary STL precision")
            records["normal"] = normals / length[:, None]
            records["vertices"] = tri
            result.write(records.tobytes())
    return result.getvalue()


def _three_mf(meshes: list[Mesh]) -> bytes:
    def member(name):
        info = zipfile.ZipInfo(name)  # keep the export independent of the local clock
        info.compress_type = zipfile.ZIP_DEFLATED
        return info

    result = io.BytesIO()
    with zipfile.ZipFile(result, "w") as z:
        z.writestr(
            member("[Content_Types].xml"),
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>',
        )
        z.writestr(
            member("_rels/.rels"),
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rel-1" Target="/{_MODEL}" Type="{_REL}"/></Relationships>',
        )
        with z.open(member(_MODEL), "w") as stream:
            stream.write(f'<model unit="millimeter" xml:lang="en-US" xmlns="{_CORE}"><resources>'.encode())
            for i, m in enumerate(meshes, 1):
                if any(ord(c) < 32 and c not in "\t\n\r" for c in m.name):
                    raise ValueError("Object name contains an invalid XML character")
                stream.write(f'<object id="{i}" type="model" name={quoteattr(m.name)}><mesh><vertices>'.encode())
                for start in range(0, len(m.vertices), 4096):
                    stream.write(
                        "".join(
                            f'<vertex x="{x}" y="{y}" z="{z}"/>'
                            for x, y, z in m.vertices[start : start + 4096].tolist()
                        ).encode()
                    )
                stream.write(b"</vertices><triangles>")
                for start in range(0, len(m.faces), 4096):
                    stream.write(
                        "".join(
                            f'<triangle v1="{a}" v2="{b}" v3="{c}"/>'
                            for a, b, c in m.faces[start : start + 4096].tolist()
                        ).encode()
                    )
                stream.write(b"</triangles></mesh></object>")
            stream.write(b"</resources><build>")
            for i in range(1, len(meshes) + 1):
                stream.write(f'<item objectid="{i}"/>'.encode())
            stream.write(b"</build></model>")
    return result.getvalue()


def write_plate(meshes: list[Mesh], fmt: str) -> bytes:
    """Write a plate of already-positioned parts. STL necessarily flattens them into one triangle soup."""
    if not meshes:
        raise ValueError("No parts to write")
    budget = _Budget()
    for m in meshes:
        budget.use(len(m.vertices), len(m.faces), 1)
        _faces(m.vertices, m.faces)
    if fmt == "3mf":
        return _three_mf(meshes)
    if fmt == "stl":
        return _binary(meshes)
    raise ValueError("Expected 3mf or stl")
