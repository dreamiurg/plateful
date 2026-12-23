"""Read and write a Bambu Studio project (.3mf).

`save` changes `<item transform>` values in 3D/3dmodel.model (X/Y and rotation about Z only), adds `<plate>` blocks
or removes trailing empty ones in model_settings.config, and drops sliced G-code, which no longer matches. Per-plate
settings (a manual filament map, a plate's own print sequence) stay with the plate number. `Project.edits` for by-layer
printing are written into project_settings.config key by key, and `Project.plate_edits` into the
plates' metadata. Everything else is copied byte for byte. The files are edited as text: an ElementTree round-trip
would rename the `p:` prefix that requiredextensions="p" depends on, and a JSON round-trip would change the line
endings of a project saved on Windows.

A part's filaments are its object's, parts' and modifiers' extruders, the filaments painted on it, and the support
filaments when supports are on for it."""

import json
import math
import os
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections.abc import Iterable
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import Polygon, box

from plateful.footprint import silhouette
from plateful.model import Part, Placement
from plateful.printer import bed_corner

MODEL = "3D/3dmodel.model"
MODEL_SETTINGS = "Metadata/model_settings.config"
PROJECT_SETTINGS = "Metadata/project_settings.config"
CUSTOM_GCODE = "Metadata/custom_gcode_per_layer.xml"
LAYER_PROFILES = "Metadata/layer_heights_profile.txt"  # variable layer heights, one line per object
TOWER_KEYS = ("wipe_tower_x", "wipe_tower_y")
CORE = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
P_PATH = "{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}path"
GCODE_ENTRY = re.compile(r"Metadata/plate_\d+\.gcode(\.md5)?")
ITEM_TAG = re.compile(r"<item\b[^>]*>")
TRANSFORM = re.compile(r"""\btransform\s*=\s*("[^"]*"|'[^']*')""")
OBJECT_TAG = re.compile(rb'<object id="(\d+)"')
VERTEX = re.compile(rb'<vertex x="([^"]*)" y="([^"]*)" z="([^"]*)"')
TRIANGLE = re.compile(rb'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"')
PAINT = re.compile(rb'paint_color="([0-9A-Fa-f]+)"')
PAINT_SUPPORTS = b'paint_supports="'  # supports painted on by hand (enforcers and blockers)


@dataclass
class Project:
    path: Path
    parts: list[Part]  # printable items on unlocked plates; footprint in that plate's local frame
    plate_count: int
    locked: set[int]  # 0-based indices of locked plates
    # plates Plateful puts nothing on: locked plates, plates with unprintable items, and `supported` plates
    fixed: set[int]
    settings: dict  # parsed Metadata/project_settings.config, with `edits` applied
    plate_size: tuple[float, float]  # width, depth: bounding box of printable_area
    plate_settings: list[dict[str, str]]  # each <plate> block's metadata
    object_settings: dict[int, dict[str, str]]  # Part.key -> its object's own metadata (overrides)
    # Every build item's world matrix, plate (None for off-plate), XY bounds (None if empty) and name
    _items: list[tuple[np.ndarray, int | None, tuple | None, str]]
    _plate_blocks: int  # <plate> blocks in model_settings.config
    edits: dict = field(default_factory=dict)  # project_settings.config key -> value `save` writes; None removes it
    # Plates holding a part that prints with supports. Supports reach past the part's outline (16 mm seen for tree
    # supports), so only the layout the project came with is known to keep them clear: these plates stay as they are.
    supported: set[int] = field(default_factory=set)
    variable_layers: bool = (
        False  # some object has a variable layer height profile (Metadata/layer_heights_profile.txt)
    )
    plate_edits: dict[int, dict[str, str]] = field(default_factory=dict)  # plate index -> metadata key -> new value


def _matrix(s: str | None) -> np.ndarray:
    """12 column-major numbers `m00 m10 m20 m01 m11 m21 m02 m12 m22 tx ty tz` -> 4x4."""
    m = np.eye(4)
    if s:
        v = [float(x) for x in s.split()]
        if len(v) != 12 or not np.isfinite(v).all():
            raise ValueError(f"invalid transform {s!r}")
        m[:3, :3] = np.array(v[:9]).reshape(3, 3).T
        m[:3, 3] = v[9:]
    return m


def _format(m: np.ndarray) -> str:
    return " ".join(repr(float(x)) for x in [*m[:3, :3].T.ravel(), *m[:3, 3]])


def bed_size(settings: dict) -> tuple[float, float]:
    """Width and depth of the bounding box of a project's printable_area."""
    if not settings.get("printable_area"):
        raise ValueError("This project has no printable area. Select a printer and save the project again")
    x0, y0, x1, y1 = shapely.MultiPoint([[float(v) for v in p.split("x")] for p in settings["printable_area"]]).bounds
    return x1 - x0, y1 - y0


def plate_origin(k: int, n: int, width: float, depth: float) -> np.ndarray:
    """World XY of plate k's front-left corner when the project has n plates (Bambu Studio's plate grid)."""
    v = math.sqrt(n)
    r = round(v)
    cols = r + 1 if v > r else r
    return np.array([(k % cols) * width * 1.2, -(k // cols) * depth * 1.2])


def _plate_boxes(n: int, w: float, d: float, corner):
    return [box(x, y, x + w, y + d) for x, y in (plate_origin(k, n, w, d) + corner for k in range(n))]


def _paint_states(code: str) -> set[int]:
    """Extruder numbers in one triangle's paint_color, Bambu's (PrusaSlicer's) TriangleSelector tree: hex digits read
    from the end, bits least significant first; per node 2 bits of split sides (0 = leaf, else 2 more bits and
    sides + 1 children follow), per leaf 2 bits of state, and 4 more bits (state = 3 + value) when those read 3."""
    bits = [(int(ch, 16) >> i) & 1 for ch in reversed(code) for i in range(4)]
    pos, todo, states = 0, 1, set()

    def take(n):
        nonlocal pos
        pos += n
        return sum(b << i for i, b in enumerate(bits[pos - n : pos]))

    while todo:
        todo -= 1
        if sides := take(2):
            take(2)
            todo += sides + 1
        else:
            state = take(2)
            states.add(3 + take(4) if state == 3 else state)
    return states


def _mesh(segment: bytes) -> tuple[np.ndarray, np.ndarray, set[int], bool]:
    """Vertices, faces, the extruders painted on the faces (0, not painted, left out), and whether supports are
    painted on."""
    v = np.array(VERTEX.findall(segment)).reshape(-1, 3).astype(float)
    f = np.array(TRIANGLE.findall(segment)).reshape(-1, 3).astype(np.int64)
    if len(v) != segment.count(b"<vertex") or len(f) != segment.count(b"<triangle "):
        raise ValueError("unexpected <vertex>/<triangle> attribute layout; only Bambu-style meshes are supported")
    if not len(f) or not np.isfinite(v).all() or f.max() >= len(v):
        raise ValueError("a mesh is empty, or has invalid coordinates or a triangle with a missing vertex")
    painted = set().union(*(_paint_states(c.decode()) for c in set(PAINT.findall(segment)))) - {0}
    return v, f, painted, PAINT_SUPPORTS in segment


@contextmanager
def _readable(path: Path):
    """One readable ValueError for whatever a damaged archive, XML or JSON makes the parsers raise."""
    try:
        yield
    except (
        *(ET.ParseError, zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, json.JSONDecodeError),
        *(UnicodeDecodeError, LookupError, AttributeError, TypeError),
    ) as e:
        raise ValueError(f"{path.name} is damaged or incomplete ({e}). Open it in your slicer and save it again") from e


class _Meshes:
    """Mesh objects by (zip entry, object id), parsed on first use: object files also hold modifier meshes."""

    def __init__(self, zf: zipfile.ZipFile):
        self.zf = zf
        self.index: dict[str, tuple[bytes, dict[str, tuple[int, int]]]] = {}
        self.cache: dict[tuple[str, str], tuple[np.ndarray, np.ndarray, set[int], bool]] = {}

    def get(self, entry: str, object_id: str) -> tuple[np.ndarray, np.ndarray, set[int], bool]:
        if (entry, object_id) not in self.cache:
            if entry not in self.index:
                data = self.zf.read(entry)
                starts = [(m.group(1).decode(), m.start()) for m in OBJECT_TAG.finditer(data)]
                ends = [s for _, s in starts[1:]] + [len(data)]
                self.index[entry] = (data, {oid: (s, e) for (oid, s), e in zip(starts, ends)})
            data, spans = self.index[entry]
            if object_id not in spans:
                raise ValueError(f"{entry} has no object {object_id}")
            s, e = spans[object_id]
            self.cache[entry, object_id] = _mesh(data[s:e])
        return self.cache[entry, object_id]


def load(path: str | Path) -> Project:
    """Read a Bambu Studio project and trace each item's outline."""
    path = Path(path)
    if not zipfile.is_zipfile(path):
        raise ValueError(f"{path} is not a .3mf file. Give Plateful a project saved by Bambu Studio")
    with _readable(path), zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        for entry in (MODEL, MODEL_SETTINGS, PROJECT_SETTINGS):
            if entry not in names:
                raise ValueError(
                    f"{path} is not a Bambu Studio project (it has no {entry}). "
                    "Open it in Bambu Studio, save it as a project, and run Plateful on that file"
                )
        variable_layers = LAYER_PROFILES in names and b"object_id=" in zf.read(LAYER_PROFILES)
        root = ET.fromstring(zf.read(MODEL))
        config = ET.fromstring(zf.read(MODEL_SETTINGS))
        settings = json.loads(zf.read(PROJECT_SETTINGS))
        if (unit := root.get("unit", "millimeter")) != "millimeter":
            raise ValueError(f"{path.name} is in {unit} units. Open it in Bambu Studio and save it as a project again")
        if str(settings.get("enable_prime_tower")) in ("1", "true") and not all(
            map(settings.get, (*TOWER_KEYS, "prime_tower_width"))
        ):
            raise ValueError(
                f"{path.name} has a prime tower without a position or width. Open it in your slicer and save it again"
            )
        meshes = _Meshes(zf)

        objects = {}  # id -> [(entry, object id, 4x4)], the object's volumes
        for obj in root.iter(f"{CORE}object"):
            comps = obj.find(f"{CORE}components")
            if comps is None:  # inline mesh, as some third-party exports write
                objects[obj.get("id")] = [(MODEL, obj.get("id"), np.eye(4))]
            else:
                objects[obj.get("id")] = [
                    (c.get(P_PATH, "/" + MODEL).lstrip("/"), c.get("objectid"), _matrix(c.get("transform")))
                    for c in comps.iter(f"{CORE}component")
                ]

        # id -> (name, normal-part flags in component order, filaments, object metadata, has a support enforcer volume)
        meta = {}
        for obj in config.iter("object"):
            kv = {m.get("key"): m.get("value") for m in obj.findall("metadata")}
            extruder = int(kv.get("extruder") or 1)
            normal, filaments, enforcer = [], set(), False
            for part in obj.findall("part"):
                enforcer |= part.get("subtype") == "support_enforcer"
                pkv = {m.get("key"): m.get("value") for m in part.findall("metadata")}
                normal.append(part.get("subtype", "normal_part") == "normal_part")
                own = int(pkv.get("extruder") or 0)  # 0 = inherit the object's
                if normal[-1]:
                    filaments.add(own or extruder)
                elif own and part.get("subtype") == "modifier_part":
                    filaments.add(own)  # what a modifier covers prints with the modifier's filament
            meta[obj.get("id")] = (
                kv.get("name"),
                normal,
                (filaments or {extruder}) | _support_filaments(kv, settings),
                kv,
                enforcer,
            )

        plates = config.findall("plate")
        plate_settings = [{m.get("key"): m.get("value") for m in plate.findall("metadata")} for plate in plates]
        locked = {k for k, kv in enumerate(plate_settings) if kv.get("locked") == "true"}
        n = max(1, len(plates))
        w, d = bed_size(settings)
        corner = np.array(bed_corner(settings))
        plate_boxes = _plate_boxes(n, w, d, corner)

        items, parts, fixed, object_settings, supported = [], [], set(locked), {}, set()
        build = root.find(f"{CORE}build")
        build_items = list(build.iter(f"{CORE}item")) if build is not None else []
        for key, item in enumerate(build_items):
            oid = item.get("objectid")
            world = _matrix(item.get("transform"))
            if oid not in objects:
                raise ValueError(f"build item {key + 1} points at object {oid}, which the project does not define")
            name, normal, filaments, kv, enforced = meta.get(oid, (None, [], {1}, {}, False))
            name = name or item.get("name") or f"object {oid}"
            volumes = objects[oid]
            if normal and len(normal) != len(volumes):
                # part ids repeat inside one object, so parts and components can only be matched by order
                raise ValueError(f"object {oid}: {len(normal)} parts in {MODEL_SETTINGS}, {len(volumes)} components")
            # one silhouette for all normal volumes, so hole and sliver cleanup sees the whole object
            vs, fs = [], []
            offset, painted, by_hand = 0, set(), False
            for i, (entry, vid, m) in enumerate(volumes):
                if not normal or normal[i]:
                    v, f, p, e = meshes.get(entry, vid)
                    painted |= p
                    by_hand |= e
                    vs.append(v @ m[:3, :3].T + m[:3, 3])
                    fs.append(f + offset)
                    offset += len(v)
            footprint = silhouette(np.concatenate(vs), np.concatenate(fs), world) if vs else Polygon()
            filaments = filaments | painted
            plate = None
            if not footprint.is_empty:
                bbox = box(*footprint.bounds)
                plate = next((k for k, pb in enumerate(plate_boxes) if pb.intersects(bbox)), None)
            items.append((world, plate, None if footprint.is_empty else footprint.bounds, name))
            if plate is None or plate in locked or item.get("printable", "1") in ("0", "false"):
                fixed.update({plate} - {None})
                continue
            if _prints_supports(kv, settings, enforced or by_hand):
                supported.add(plate)
            ox, oy = plate_origin(plate, n, w, d) + corner
            object_settings[key] = kv
            parts.append(
                Part(
                    key=key,
                    name=name,
                    footprint=affinity.translate(footprint, -ox, -oy),
                    filaments=frozenset(filaments),
                    plate=plate,
                )
            )
    return Project(
        path,
        parts,
        n,
        locked,
        fixed | supported,
        settings,
        (w, d),
        plate_settings,
        object_settings,
        items,
        len(plates),
        supported=supported,
        variable_layers=variable_layers,
    )


def _prints_supports(obj: dict, settings: dict, by_hand: bool) -> bool:
    """Whether this object prints with supports: they are on for it (its own setting, else the project's), and the
    support type is an automatic one or supports were put on it by hand (painted, or an enforcer volume).
    shortcut: with an automatic type every such object counts, also one with no overhang to support; upgrade by
    finding overhangs in the mesh, which lets Plateful pack the plates this leaves alone for nothing."""

    def get(k):
        return obj.get(k, settings.get(k))

    return str(get("enable_support")) in ("1", "true") and (by_hand or "manual" not in str(get("support_type")))


def _support_filaments(obj: dict, settings: dict) -> set[int]:
    """Filaments supports print with, when supports are on for this object (its own setting, else the project's).
    0 means "the part's own filament", which is already counted."""

    def get(k):
        return obj.get(k, settings.get(k))

    if str(get("enable_support")) not in ("1", "true"):
        return set()
    return {int(get(k) or 0) for k in ("support_filament", "support_interface_filament")} - {0}


def _new_plates(text: str, first: int, last: int) -> str:
    """Insert minimal <plate> blocks with plater_id first..last before <assemble> (or </config>)."""
    plate = re.search(r"\n([ \t]*)<plate>\s*?\n([ \t]*)<", text)
    outer, inner = (plate.group(1), plate.group(2)) if plate else ("  ", "    ")
    blocks = "".join(
        f'{outer}<plate>\n{inner}<metadata key="plater_id" value="{i}"/>\n'
        f'{inner}<metadata key="plater_name" value=""/>\n{inner}<metadata key="locked" value="false"/>\n{outer}</plate>\n'
        for i in range(first, last + 1)
    )
    at = re.search(r"^[ \t]*<assemble>", text, re.M) or re.search(r"^[ \t]*</config>", text, re.M)
    return text[: at.start()] + blocks + text[at.start() :]


def _drop_plates(text: str, drop: set[int]) -> str:
    """Remove the <plate> blocks at the 0-based positions in `drop`; the blocks left are numbered 1, 2, ... in order.
    A block keeps its own thumbnail file names: the pictures are stale after any move, and Bambu Studio redraws them."""
    out, cursor, n = [], 0, 0
    for k, m in enumerate(re.finditer(r"[ \t]*<plate>.*?</plate>[ \t]*\n?", text, re.S)):
        out.append(text[cursor : m.start()])
        cursor = m.end()
        if k not in drop:
            n += 1
            out.append(re.sub(r'(<metadata key="plater_id" value=")\d+"', rf'\g<1>{n}"', m.group(), count=1))
    return "".join(out) + text[cursor:]


def _drop_custom_gcode(text: str, now: dict[int, int]) -> str:
    """custom_gcode_per_layer.xml (pauses and filament changes by layer) with each <plate> block renumbered from
    its plate to now[plate], and the blocks of plates not in `now` removed."""

    def block(m: re.Match) -> str:
        k = int(m.group(2)) - 1
        return f'{m.group(1)}"{now[k] + 1}"{m.group(3)}' if k in now else ""

    return re.sub(r'([ \t]*<plate>\s*<plate_info id=)"(\d+)"(.*?</plate>[ \t]*\n?)', block, text, flags=re.S)


def _settings_spans(text: str) -> tuple[str, dict[str, tuple[int, int, int]]]:
    """Find the indentation and each top-level key's line start, value start and value end."""
    # OrcaSlicer indents with tabs. Match only the outer keys, even when a nested key has the same name.
    first = re.search(r'^([ \t]+)"', text, re.M)
    if not first:
        raise ValueError("Cannot edit the formatting of project_settings.config safely")
    indent = first.group(1)
    decode = json.JSONDecoder().raw_decode
    spans = {}
    for m in re.finditer(rf'^{indent}"((?:[^"\\]|\\.)*)"[ \t]*:\s*', text, re.M):
        spans[json.loads(f'"{m.group(1)}"')] = (m.start(), m.end(), decode(text, m.end())[1])
    if not spans:
        raise ValueError("Cannot edit the formatting of project_settings.config safely")
    return indent, spans


def _edit_settings(text: str, edits: dict) -> str:
    """project_settings.config text with each top-level key in `edits` set to its value (None: removed, a key the
    file lacks: added in sorted order, as Bambu Studio writes them). Other lines stay byte for byte."""
    nl = "\r\n" if "\r\n" in text else "\n"
    expected = json.loads(text)
    indent, spans = _settings_spans(text)
    names = list(spans)  # finditer visits keys in file order
    ops = []  # (start, end, replacement) on the original text, applied front to back
    for key, value in sorted(edits.items()):  # sorted: keys inserted at one spot land in order
        if key in spans:
            line, start, end = spans[key]
            if value is not None:
                ops.append((start, end, _json_value(value, nl, indent)))
            elif comma := re.match(r",[ \t]*\r?\n", text[end:]):  # drop the line and the comma after it
                ops.append((line, end + comma.end(), ""))
            else:  # the last key: drop the comma before it instead
                prev = spans[names[names.index(key) - 1]][2]
                ops.append((prev, end, ""))
        elif value is not None:  # insert before the first key that sorts after it, else after the last one
            entry = f"{indent}{json.dumps(key)}: {_json_value(value, nl, indent)}"
            after = next((k for k in names if k > key), None)
            last = spans[names[-1]][2]
            ops.append(
                (spans[after][0], spans[after][0], entry + "," + nl) if after else (last, last, "," + nl + entry)
            )
        if value is None:
            expected.pop(key, None)
        else:
            expected[key] = value
    out, cursor = [], 0
    for start, end, new in sorted(ops, key=lambda op: (op[0], op[1])):  # stable: same-spot inserts keep key order
        assert start >= cursor, "overlapping edits"
        out += [text[cursor:start], new]
        cursor = end
    text = "".join(out) + text[cursor:]
    if json.loads(text) != expected:  # the text edits must mean exactly the intended settings
        raise RuntimeError("internal error: editing project_settings.config went wrong; nothing was written")
    return text


def _json_value(value, nl: str, indent: str) -> str:
    return json.dumps(value, indent=indent, ensure_ascii=False).replace("\n", nl + indent)


def _edit_plates(text: str, plate_edits: dict[int, dict[str, str]]) -> str:
    """model_settings.config text with the k-th <plate> block's metadata values replaced (the keys must exist)."""
    spans = [m.span() for m in re.finditer(r"<plate>.*?</plate>", text, re.S)]
    for k in sorted(plate_edits, reverse=True):
        s, e = spans[k]
        block = text[s:e]
        for key, value in plate_edits[k].items():
            new = xml_escape(value, {'"': "&quot;"})
            block, n = re.subn(
                rf'(<metadata key="{re.escape(key)}" value=")[^"]*"',
                lambda m, new=new: f'{m.group(1)}{new}"',  # type: ignore[misc]  # mypy cannot infer a defaulted lambda
                block,
            )
            assert n == 1, f"plate {k + 1} has no {key} metadata"
        text = text[:s] + block + text[e:]
    return text


def save(project: Project, placements: list[Placement], out_path: str | Path, dropped: Iterable[int] = ()) -> int:
    """Write a copy of the project with `placements` and the project's edits applied; returns the plate count
    written. Items not placed keep their place on their plate. Trailing plates left with no item are dropped, unless
    locked. So are the project's plates in `dropped`, which must end up empty: the plates after them move up with
    everything on them and their own settings, and placements name plates as numbered after that."""
    out_path = Path(out_path)
    if out_path.resolve() == project.path.resolve():
        raise ValueError(f"refusing to overwrite the input {project.path}")
    parts = {p.key: p for p in project.parts}
    moves = {p.key: p for p in placements}
    if unknown := set(moves) - set(parts):
        raise ValueError(f"placements for keys that are not movable parts: {sorted(unknown)}")
    n_old = project.plate_count
    gone = set(dropped)
    kept = [k for k in range(n_old) if k not in gone]  # the project's plates that stay, in order
    now = {k: i for i, k in enumerate(kept)}  # a kept plate's index in the output
    for k, (_, plate, _, name) in enumerate(project._items):
        if k not in moves and plate is not None and plate not in now:
            raise ValueError(f"plate {plate + 1} cannot be removed: {name!r} is still on it")
    final = [moves[k].plate if k in moves else now.get(item[1]) for k, item in enumerate(project._items)]
    n_new = max([len(kept), *(p.plate + 1 for p in placements)])
    while n_new > 1 and n_new - 1 not in final and not (n_new <= len(kept) and kept[n_new - 1] in project.locked):
        n_new -= 1
    w, d = project.plate_size
    corner = np.array(bed_corner(project.settings))
    edits = dict(project.edits)
    # a plate past the end of these lists gets Bambu Studio's default tower spot, not the first plate's, which is
    # where Plateful kept clear of (on an A1 mini the default lies off the bed): write it out
    stored = [list(v or []) for v in map(project.settings.get, TOWER_KEYS)]
    xs, ys = (
        [v[k] if k < len(v) else v[0] for k in kept] if v and len(kept) < n_old else list(v) for v in stored
    )  # a kept plate takes its spot along
    xs, ys = ((v + v[:1] * (n_new - len(v)) if v else []) for v in (xs, ys))
    if xs and ys:
        # A plate that now prints several filaments gets a prime tower, and the spot stored for it may be one where
        # a real tower runs off the bed (Bambu Studio never drew one there). Give it the spot of the plate its parts
        # came from, where these filaments already printed with a tower. The packer kept clear of every stored spot.
        used: dict[int, frozenset[int]] = {}
        for part in project.parts:
            used[part.plate] = used.get(part.plate, frozenset()) | part.filaments
        for k in range(n_new):
            here = [parts[q.key] for q in placements if q.plate == k]
            if len(frozenset().union(*(part.filaments for part in here))) > 1:
                src = max((part.plate for part in here), key=lambda j: (len(used[j]), -j))
                # a plate past the end of the lists reads the first plate's spot, as prime_tower_keep_out does
                xs[k], ys[k] = (v[src] if src < len(v) else v[0] for v in stored)
        edits |= {k: v for k, v in zip(TOWER_KEYS, (xs, ys)) if v != project.settings[k]}
    boxes = _plate_boxes(n_new, w, d, corner)
    for _, plate, bounds, name in project._items:
        if plate is None and bounds and n_new != n_old and any(b.intersects(box(*bounds)) for b in boxes):
            raise ValueError(
                f"{name!r} lies off every plate, and with {n_new} plates on this bed a plate would open under it and "
                "print it: move it onto a plate or delete it in Bambu Studio, then run Plateful again"
            )

    transforms = {}  # item index -> new transform text
    for key, (m, plate, _, _) in enumerate(project._items):
        if plate is None:
            continue  # on no plate: stays where it is
        if key in moves:
            p = moves[key]
            c, s = math.cos(math.radians(p.angle)), math.sin(math.radians(p.angle))
            rot = np.array([[c, -s], [s, c]])
            t = plate_origin(p.plate, n_new, w, d) + corner + (p.dx, p.dy)
            t -= rot @ (plate_origin(plate, n_old, w, d) + corner)
        else:
            rot, t = np.eye(2), plate_origin(now[plate], n_new, w, d) - plate_origin(plate, n_old, w, d)
        if np.array_equal(rot, np.eye(2)) and not t.any():
            continue  # unchanged: keep the original text byte for byte
        new = m.copy()
        new[:2] = rot @ m[:2]  # left-multiply: tilt, mirror, scale and the Z row stay as they are
        new[:2, 3] += t
        transforms[key] = _format(new)

    with _readable(project.path), zipfile.ZipFile(project.path) as zin:
        changed = {}
        if transforms:
            model = zin.read(MODEL).decode()
            b = model.index("<build")
            tags = list(ITEM_TAG.finditer(model, b))
            if len(tags) != len(project._items):
                raise ValueError("unexpected <item> layout. Open the project in Bambu Studio and save it again")
            for key in sorted(transforms, reverse=True):
                tag = tags[key]
                value = f'transform="{transforms[key]}"'
                new_tag, found = TRANSFORM.subn(value, tag.group())
                if not found:
                    new_tag = tag.group().replace("<item", f"<item {value}", 1)
                model = model[: tag.start()] + new_tag + model[tag.end() :]
            changed[MODEL] = model.encode()
        if edits:
            changed[PROJECT_SETTINGS] = _edit_settings(zin.read(PROJECT_SETTINGS).decode(), edits).encode()
        stale = transforms or edits or project.plate_edits  # sliced G-code no longer matches
        blocks = [k for k in range(project._plate_blocks) if k in now or k >= n_old][:n_new]  # the blocks to keep
        if stale or n_new != project._plate_blocks:
            cfg = zin.read(MODEL_SETTINGS).decode()
            if stale:
                cfg = re.sub(r'(<metadata key="gcode_file" value=")[^"]*"', r'\1"', cfg)
            if project.plate_edits:
                cfg = _edit_plates(cfg, project.plate_edits)
            if len(blocks) < project._plate_blocks:
                cfg = _drop_plates(cfg, set(range(project._plate_blocks)) - set(blocks))
            if n_new > len(blocks):
                cfg = _new_plates(cfg, len(blocks) + 1, n_new)
            changed[MODEL_SETTINGS] = cfg.encode()
        if len(kept) < n_old and CUSTOM_GCODE in zin.namelist():
            changed[CUSTOM_GCODE] = _drop_custom_gcode(zin.read(CUSTOM_GCODE).decode(), now).encode()
        # written beside the output, then moved into place: a failure never leaves a broken file at out_path
        fd, tmp = tempfile.mkstemp(dir=out_path.parent, prefix=f".{out_path.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f, zipfile.ZipFile(f, "w") as zout:
                for info in zin.infolist():
                    if stale and GCODE_ENTRY.fullmatch(info.filename):
                        continue
                    zout.writestr(info, changed.get(info.filename) or zin.read(info))
            umask = os.umask(0)
            os.umask(umask)
            os.chmod(tmp, 0o666 & ~umask)  # mkstemp makes it owner-only
            os.replace(tmp, out_path)
        except BaseException:
            os.unlink(tmp)
            raise
    return n_new
