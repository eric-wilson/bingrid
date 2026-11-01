"""Model export: turns a built solid into STL/STEP files on disk.

Separated from geometry so the builder stays I/O-free and the file-naming
convention lives in exactly one place (DRY / Single Responsibility).
"""
from __future__ import annotations

import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import List
from xml.sax.saxutils import quoteattr

import cadquery as cq

from .config import BinConfig, CanDispenserConfig, GridConfig, HolderConfig


def _trim(value: float) -> str:
    """Render a measurement for a file name: drop a trailing ``.0`` only.

    ``26.5`` stays ``26.5``; ``60.0`` becomes ``60`` so an integer-valued
    dimension does not pick up a spurious decimal, matching the tidy numeric
    tags the bin name uses.
    """
    text = f"{value:g}"
    return text


class ModelExporter:
    """Writes a solid to STL and STEP using a config-derived file name."""

    # Lip-mode painted export slices this far ABOVE the lip/body seam so the cut
    # avoids the pre-existing geometric seam (see export_3mf_painted). 0.02 mm
    # is well under one print layer, so the unpainted sliver it leaves at the
    # body-wall top is invisible.
    SEAM_SLICE_OFFSET = 0.02

    def __init__(
        self,
        output_dir: Path,
        stl_tolerance: float = 0.05,
        stl_angular_tolerance: float = 0.15,
    ):
        self.output_dir = Path(output_dir)
        self.stl_tolerance = stl_tolerance
        self.stl_angular_tolerance = stl_angular_tolerance

    def default_name(self, config: GridConfig) -> str:
        """Descriptive, reproducible base file name from the config."""
        floor_tag = "floor" if config.floor > 0 else "open"
        name = f"gridfinity_{config.grid_x}x{config.grid_y}_{floor_tag}"
        if config.opening_style == "socket":
            name += "_socket"
        elif config.taper.enabled:
            name += f"_taper{config.taper.angle_deg}"
        if config.magnet.enabled:
            name += f"_mag_{config.magnet.diameter}x{config.magnet.depth}"
            if config.magnet.orientation == "vertical":
                name += "_vmag"
            elif config.magnet.shape == "round":
                name += "_round"
        if config.connector.enabled:
            name += "_connect"
        return name

    def bin_default_name(self, config: BinConfig) -> str:
        """Descriptive, reproducible base file name for a bin config.

        A separate method (not an overload of ``default_name``) so the plate
        path stays byte-stable. Pattern: ``bin_{x}x{y}_u{units}`` + ``_lip`` /
        ``_nolip`` + ``_floor{floor}`` (float form, e.g. ``floor1.0``) only when
        ``floor > 0``; the ``_floor`` tag is omitted entirely when floor == 0.
        """
        name = f"bin_{config.grid_x}x{config.grid_y}_u{config.height_units}"
        name += "_lip" if config.stacking_lip else "_nolip"
        if config.floor > 0:
            name += f"_floor{config.floor}"
        return name

    def holder_default_name(self, config: HolderConfig) -> str:
        """Descriptive, reproducible base file name for a holder config.

        A separate method (not an overload of ``bin_default_name``) so the bin
        path stays byte-stable. Pattern: ``holder_{x}x{y}_{R}x{C}_{shape}_u{units}``
        with an item-size tag -- bin grid, pocket grid (rows x cols), pocket
        shape, height units, item dims. For a 1x1 bin with a 2x2 rect grid this
        is ``holder_1x1_2x2_rect_u7_26.5x17.5``; a round grid tags the diameter
        (``..._round_u7_dia14.5``). Floats keep their trailing form so the name
        round-trips to the measurements that produced it.
        """
        b = config.bin
        name = (
            f"holder_{b.grid_x}x{b.grid_y}"
            f"_{config.grid_rows}x{config.grid_cols}"
            f"_{config.pocket_shape}_u{b.height_units}"
        )
        if config.pocket_shape == "round":
            name += f"_dia{_trim(config.item_dia)}"
        else:
            name += f"_{_trim(config.item_w)}x{_trim(config.item_d)}"
        if config.orientation == "upright":
            name += "_upright"
        return name

    def battery_default_name(self, config: HolderConfig, type_name: str) -> str:
        """Battery-tagged holder name: ``battery_<TYPE>_<holder-tail>``.

        Reuses :meth:`holder_default_name` and swaps its leading ``holder_``
        tag for ``battery_<TYPE>_`` so a preset-built holder names itself after
        the battery it was loaded with. e.g. a holder whose name is
        ``holder_1x1_2x2_round_u8_dia14.5`` with type ``AA`` becomes
        ``battery_AA_1x1_2x2_round_u8_dia14.5``.
        """
        tail = self.holder_default_name(config)
        tail = tail[len("holder_"):]  # strip the leading 'holder_' tag
        return f"battery_{type_name}_{tail}"

    def can_default_name(self, config: "CanDispenserConfig") -> str:
        """Reproducible base name for a can dispenser config.

        Pattern: ``can_<type-or-custom>_<len>mm`` with optional tags
        ``_scale<S>`` (a ``--scale`` working miniature; S at 4 significant
        digits, the type/length are the full-size layout's),
        ``_nostack`` (stacking off), ``_nofinger`` (finger cutouts off),
        ``_gf`` (gridfinity base on), ``_flat`` (``--print-orientation flat``,
        last). A 406 mm soda dispenser -> ``can_soda_406mm``; a
        custom 70x120 can -> ``can_70x120_406mm``. Floats use the same
        :func:`_trim` helper the bin/holder names use. The preset name is
        recovered via a LAZY import of ``cans`` (keeping the module import path
        light, the way the painted-export methods import trimesh lazily).
        """
        from . import cans

        scale = getattr(config, "scale", 1.0)
        config = getattr(config, "layout", None) or config
        type_name = None
        for name, preset in cans.PRESETS.items():
            if (config.can_dia == preset.diameter
                    and config.can_length == preset.length):
                type_name = name
                break
        if type_name is None:
            type_name = f"{_trim(config.can_dia)}x{_trim(config.can_length)}"

        length_mm = int(round(config.total_length))
        name = f"can_{type_name}_{length_mm}mm"
        if scale < 1:
            name += f"_scale{scale:.4g}"
        if not config.stack:
            name += "_nostack"
        if not config.finger_cutout:
            name += "_nofinger"
        if config.gridfinity_base:
            name += "_gf"
        if config.print_orientation == "flat":
            name += "_flat"
        return name

    def can_segment_name(self, base: str, index: int, count: int) -> str:
        """Per-segment name: ``<base>_seg<index+1>of<count>``.

        e.g. ``can_default_name`` + ``(0, 2)`` -> ``can_soda_406mm_seg1of2``.
        """
        return f"{base}_seg{index + 1}of{count}"

    def can_test_can_name(self, base: str) -> str:
        """Test-can name (``--test-can``): ``<base>_testcan``.

        e.g. ``can_chunky_406mm_scale0.25`` -> ``can_chunky_406mm_scale0.25_testcan``.
        """
        return f"{base}_testcan"

    def can_print_orient(self, model: cq.Workplane, pose) -> cq.Workplane:
        """Rotate a use-frame can segment into its print pose (export only).

        ``pose`` is a :class:`~bingrid.config.CanPrintPose`; only its ``up``,
        ``model_xmax`` and ``model_zmax`` are read (the use-frame bounds are
        x in [0, xmax], y centered, z in [0, zmax]), so the result has min
        z = 0 and is centered in XY without reading a (loose) OCC bbox.

        * ``+Z``: unchanged (floor down).
        * ``+X`` up: -90 deg about +Y (x' = -z, z' = x), the x = 0 end on the bed.
        * ``-X`` up: +90 deg about +Y (x' = z, z' = -x), the x = xmax end on the bed.
        """
        if pose.up == "+Z":
            return model
        if pose.up == "+X":
            return model.rotate((0, 0, 0), (0, 1, 0), -90).translate(
                (pose.model_zmax / 2.0, 0.0, 0.0)
            )
        if pose.up == "-X":
            return model.rotate((0, 0, 0), (0, 1, 0), 90).translate(
                (-pose.model_zmax / 2.0, 0.0, pose.model_xmax)
            )
        raise ValueError(f"unknown print pose {pose.up!r}")

    def export(
        self,
        model: cq.Workplane,
        config: "GridConfig | BinConfig | CanDispenserConfig",
        name: str | None = None,
    ) -> List[Path]:
        """Export STL and STEP; returns the paths written."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        base = name or self.default_name(config)

        stl_path = self.output_dir / f"{base}.stl"
        step_path = self.output_dir / f"{base}.step"

        cq.exporters.export(
            model,
            str(stl_path),
            tolerance=self.stl_tolerance,
            angularTolerance=self.stl_angular_tolerance,
        )
        cq.exporters.export(model, str(step_path))
        return [stl_path, step_path]

    def export_split(
        self,
        body: cq.Workplane,
        lip: cq.Workplane,
        config: BinConfig,
        name: str | None = None,
    ) -> List[Path]:
        """Export the bin body and lip as SEPARATE STL meshes.

        Writes ``{base}_body.stl`` + ``{base}_lip.stl`` (STL is per-body) plus a
        combined ``{base}.step`` for reference. Returns the paths written.
        """
        self.output_dir.mkdir(parents=True, exist_ok=True)
        base = name or self.bin_default_name(config)

        body_path = self.output_dir / f"{base}_body.stl"
        lip_path = self.output_dir / f"{base}_lip.stl"
        step_path = self.output_dir / f"{base}.step"

        cq.exporters.export(
            body,
            str(body_path),
            tolerance=self.stl_tolerance,
            angularTolerance=self.stl_angular_tolerance,
        )
        cq.exporters.export(
            lip,
            str(lip_path),
            tolerance=self.stl_tolerance,
            angularTolerance=self.stl_angular_tolerance,
        )
        cq.exporters.export(body.union(lip), str(step_path))
        return [body_path, lip_path, step_path]

    def export_3mf(
        self,
        body: cq.Workplane,
        lip: cq.Workplane,
        config: BinConfig,
        name: str | None = None,
    ) -> List[Path]:
        """Export the bin body and lip as TWO named bodies in ONE ``.3mf``.

        Writes a single ``{base}.3mf`` 3D Manufacturing Format package holding
        two separate, pre-aligned bodies named ``body`` and ``lip``. Opened in a
        slicer (Bambu Studio / OrcaSlicer) the parts arrive already separated and
        aligned, ready for per-body filament assignment — the single-file
        alternative to the dual-STL :meth:`export_split`.

        CadQuery 2.8 cannot emit ``.3mf`` itself, so each solid is tessellated to
        a mesh via trimesh (reusing the exporter's STL tolerance so surface
        quality matches the STL output) and the two named meshes are written with
        trimesh's 3MF writer. Both bodies share the bin origin, so they load
        pre-aligned (the lip sits exactly on top of the body).

        trimesh's 3MF writer needs ``lxml`` (declared in ``requirements.txt``);
        importing trimesh here keeps the heavy dependency out of the import path
        of the STL/STEP exporters.
        """
        import trimesh

        self.output_dir.mkdir(parents=True, exist_ok=True)
        base = name or self.bin_default_name(config)
        out_path = self.output_dir / f"{base}.3mf"

        # Tessellate each solid through a temp STL (same tolerances as the STL
        # output) and load it as a trimesh mesh, then clean the temp files up.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            scene = trimesh.Scene()
            for geom_name, solid in (("body", body), ("lip", lip)):
                stl_tmp = tmp_dir / f"{geom_name}.stl"
                cq.exporters.export(
                    solid,
                    str(stl_tmp),
                    tolerance=self.stl_tolerance,
                    angularTolerance=self.stl_angular_tolerance,
                )
                mesh = trimesh.load(str(stl_tmp), force="mesh")
                scene.add_geometry(mesh, geom_name=geom_name)
            scene.export(str(out_path))

        return [out_path]

    def export_3mf_painted(
        self,
        model: cq.Workplane,
        config: BinConfig,
        name: str | None = None,
    ) -> List[Path]:
        """Export the single bin solid as a Bambu-compatible painted ``.3mf``.

        The whole bin is ONE mesh. One region is painted to a second
        filament/extruder via a Bambu per-triangle ``paint_color`` attribute,
        the way a real Gridfinity bin paints its colored rim. The base object is
        filament/extruder 1; painted faces carry ``paint_color="8"`` (extruder
        2 by default). This is the single-mesh alternative to the two-body
        :meth:`export_3mf`.

        Which region is painted depends on ``config.paint_mode``:

        * ``"lip"`` (the DEFAULT): the stacking lip -- every face at or above
          the single lip/body seam plane ``z = config.total_height`` up to the
          part top. The lip is the last region printed, so coloring it means one
          color change near the end and a clean two-tone "black body, colored
          rim".
        * ``"band"``: the arbitrary mid-wall horizontal band
          ``config.resolved_color_band_start .. config.color_band_top`` in part
          z -- the explicit opt-in, matching the legacy behavior.

        Algorithm (shared by both modes):

        1. Tessellate the solid to a trimesh mesh through a temp STL (same
           tolerances as the STL output, so surface quality matches).
        2. Slice the mesh at the mode's z-plane(s) so NO triangle spans a paint
           boundary: for each plane, split into the pieces below and above and
           concatenate them back. Faces that crossed a plane get subdivided
           along it; the closed solid is preserved. Lip mode slices at the one
           seam plane; band mode slices at the two band planes.
        3. Weld the coincident seam vertices into one shared pool, then classify
           each face by centroid z against the mode's ``[lo, hi]`` range. Because
           slicing removed every straddling triangle, centroid and all-vertex
           classification agree, so each painted face is just ``paint_color="8"``.
        4. Write the OPC (zip) ``.3mf`` by hand (:meth:`_write_painted_3mf`):
           trimesh's generic 3MF writer emits neither Bambu ``paint_color`` nor
           ``Metadata/model_settings.config``, so it cannot carry the paint.

        The writer itself uses only stdlib ``zipfile`` / ElementTree-free string
        XML + ``uuid``; trimesh is used only to tessellate and slice.
        """
        import numpy as np
        import trimesh

        self.output_dir.mkdir(parents=True, exist_ok=True)
        base = name or self.bin_default_name(config)
        out_path = self.output_dir / f"{base}.3mf"

        with tempfile.TemporaryDirectory() as tmp:
            stl_tmp = Path(tmp) / "painted.stl"
            cq.exporters.export(
                model,
                str(stl_tmp),
                tolerance=self.stl_tolerance,
                angularTolerance=self.stl_angular_tolerance,
            )
            mesh = trimesh.load(str(stl_tmp), force="mesh")

        # Select the slice plane(s) and the painted z-range [lo, hi] from the
        # mode. Lip mode: one plane just above the lip/body seam, paint
        # everything above it up to the part top. Band mode: the two band
        # planes, paint between them.
        eps = 1e-6
        if config.paint_mode == "band":
            lo = config.resolved_color_band_start
            hi = config.color_band_top
            planes = (lo, hi)
        else:  # "lip"
            # The lip/body seam is at total_height, but that plane coincides with
            # the pre-existing geometric seam where the body and lip solids meet;
            # slicing exactly there collapses onto the seam's near-coincident
            # tessellation and leaves non-manifold edges that no weld can close.
            # Slice a hair ABOVE the seam instead (SEAM_SLICE_OFFSET, 0.02 mm --
            # well under one layer) so the cut lands in clean wall geometry. The
            # painted region is then the lip from this plane up; the unpainted
            # 0.02 mm ring at the very top of the body wall is sub-layer and
            # invisible in print.
            lo = config.lip_paint_bottom + self.SEAM_SLICE_OFFSET
            # One-sided: anything at or above the slice is the lip. Use the part
            # top (plus a margin) as the upper bound so top-rim faces classify in.
            hi = config.overall_height + 1.0
            planes = (lo,)

        for z in planes:
            mesh = self._slice_at_z(trimesh, mesh, z)

        # Weld coincident vertices BEFORE classifying/writing. Slicing +
        # concatenate leaves two independent vertex pools, so every seam vertex
        # (and every vertex each half already had) exists twice: adjacent
        # triangles across a seam reference different-but-coincident indices.
        # trimesh.load merges these on load so is_watertight reports true, but
        # Bambu's strict manifold check does NOT weld and sees each such shared
        # edge as two boundary (open) edges. merge_vertices() collapses the
        # coincident duplicates into one shared pool and process() normalizes
        # winding, so the emitted mesh matches a real single-pool Bambu mesh.
        # Classification MUST run after this, since welding changes the face
        # indices and vertex count.
        #
        # ``digits_vertex=5`` (1e-5 mm) forces the merge tolerance tighter than
        # trimesh's scale-derived default, which otherwise leaves some coincident
        # seam vertices unmerged (they re-index into open edges on reload). 1e-5
        # mm is far inside the 0.05 mm tessellation tolerance, so genuinely
        # distinct vertices are never falsely merged. process(validate=True)
        # normalizes winding and drops degenerate faces but re-merges at its own
        # looser default tolerance, so a second tight merge AFTER it restores the
        # single welded pool before the mesh is written.
        mesh.merge_vertices(digits_vertex=5)
        mesh.process(validate=True)
        mesh.merge_vertices(digits_vertex=5)

        # Classify by face-centroid z. After slicing no triangle spans a paint
        # boundary, so centroid classification matches the all-vertex test.
        centroid_z = np.asarray(mesh.triangles_center)[:, 2]
        in_band = (centroid_z >= lo - eps) & (centroid_z <= hi + eps)

        # Post-slice consistency guard: every face lies wholly on one side of
        # each plane (all three vertices classify the same as the centroid).
        tri_z = np.asarray(mesh.triangles)[:, :, 2]
        vert_in = (tri_z >= lo - eps) & (tri_z <= hi + eps)
        assert np.array_equal(vert_in.all(axis=1), in_band), (
            "slice left a triangle straddling a paint boundary"
        )

        # Bambu whole-face paint code: filament/extruder N -> (N << 2) in hex.
        # The unpainted base is filament 1 (no attribute); filament 2 -> 2<<2 =
        # 0b1000 -> "8" (the simple whole-face code this exporter emits).
        paint_code = format(config.color_band_extruder << 2, "X")

        self._write_painted_3mf(
            out_path,
            vertices=np.asarray(mesh.vertices, dtype=float),
            faces=np.asarray(mesh.faces, dtype=int),
            in_band=in_band,
            paint_code=paint_code,
            object_name=base,
        )
        return [out_path]

    # Bambu Studio lays build plates out in a grid of ceil(sqrt(n)) columns,
    # each plate one bed size plus this gap fraction apart (PartPlate.cpp
    # LOGICAL_PART_PLATE_GAP), rows going -Y.
    BAMBU_PLATE_GAP = 1.0 / 5.0

    @staticmethod
    def _bambu_plate_cols(count: int) -> int:
        """Bambu's ``compute_colum_count``: round(sqrt(n)), +1 if it rounded down."""
        import math

        value = math.sqrt(count)
        rounded = round(value)
        return rounded + 1 if value > rounded else rounded

    def export_3mf_plates(
        self,
        items: "List[tuple[str, cq.Workplane]]",
        bed: "tuple[float, float]",
        name: str,
    ) -> List[Path]:
        """Export several solids as ONE ``.3mf``, one object per item.

        Each ``(object_name, solid)`` becomes its own object, positioned and
        tagged (``<plate>`` entries) for its own build plate in Bambu's layout
        for a ``bed`` = (width, depth) mm printer. USER-TESTED: Bambu Studio
        ignores the plate data (no ``project_settings.config`` -> "geometry
        only" load) and opens everything on one plate; **Arrange** then puts
        each object on its own build plate. The plate data is kept because
        it's harmless and lets a full-project loader honor it.

        Meshes are tessellated with the STL tolerances and welded (one vertex
        per position) so Bambu's strict manifold check sees no open edges. Like
        the painted export, no print/printer profile is written.
        """
        import numpy as np
        import trimesh

        self.output_dir.mkdir(parents=True, exist_ok=True)
        out_path = self.output_dir / f"{name}.3mf"
        bed_w, bed_d = bed
        cols = self._bambu_plate_cols(len(items))
        stride_x = bed_w * (1.0 + self.BAMBU_PLATE_GAP)
        stride_y = bed_d * (1.0 + self.BAMBU_PLATE_GAP)

        objects = []  # (object id, name, vertices, faces, (tx, ty))
        with tempfile.TemporaryDirectory() as tmp:
            for index, (obj_name, solid) in enumerate(items):
                stl_tmp = Path(tmp) / f"plate{index}.stl"
                cq.exporters.export(
                    solid,
                    str(stl_tmp),
                    tolerance=self.stl_tolerance,
                    angularTolerance=self.stl_angular_tolerance,
                )
                mesh = trimesh.load(str(stl_tmp), force="mesh")
                mesh.merge_vertices(digits_vertex=5)
                mesh.process(validate=True)
                mesh.merge_vertices(digits_vertex=5)
                # Local frame: footprint centered on the origin, bottom at z=0.
                lo, hi = mesh.bounds
                mesh.apply_translation(
                    [-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]]
                )
                row, col = divmod(index, cols)
                tx = col * stride_x + bed_w / 2
                ty = -row * stride_y + bed_d / 2
                objects.append((
                    index + 1,
                    obj_name,
                    np.asarray(mesh.vertices, dtype=float),
                    np.asarray(mesh.faces, dtype=int),
                    (tx, ty),
                ))

        self._write_plates_3mf(out_path, objects)
        return [out_path]

    @staticmethod
    def _write_plates_3mf(out_path: Path, objects) -> None:
        """Write a Bambu project ``.3mf``: one inline-mesh object per plate."""
        obj_xml, item_xml, settings_obj, settings_plate = [], [], [], []
        for obj_id, obj_name, vertices, faces, (tx, ty) in objects:
            name_attr = quoteattr(obj_name)
            verts = "".join(
                f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>'
                for x, y, z in vertices
            )
            tris = "".join(
                f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in faces
            )
            obj_xml.append(
                f'  <object id="{obj_id}" p:UUID="{uuid.uuid4()}" type="model">\n'
                f'   <mesh>\n'
                f'    <vertices>{verts}</vertices>\n'
                f'    <triangles>{tris}</triangles>\n'
                f'   </mesh>\n'
                f'  </object>\n'
            )
            item_xml.append(
                f'  <item objectid="{obj_id}" p:UUID="{uuid.uuid4()}" '
                f'transform="1 0 0 0 1 0 0 0 1 {tx:.6f} {ty:.6f} 0" '
                'printable="1"/>\n'
            )
            # For an inline-mesh object the part id is the object's own id
            # (Bambu reads <part id> as the sub-object id).
            settings_obj.append(
                f'  <object id="{obj_id}">\n'
                f'    <metadata key="name" value={name_attr}/>\n'
                '    <metadata key="extruder" value="1"/>\n'
                f'    <metadata face_count="{len(faces)}"/>\n'
                f'    <part id="{obj_id}" subtype="normal_part">\n'
                f'      <metadata key="name" value={name_attr}/>\n'
                '      <metadata key="matrix" '
                'value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n'
                '    </part>\n'
                '  </object>\n'
            )
            settings_plate.append(
                '  <plate>\n'
                f'    <metadata key="plater_id" value="{obj_id}"/>\n'
                f'    <metadata key="plater_name" value={name_attr}/>\n'
                '    <metadata key="locked" value="false"/>\n'
                '    <model_instance>\n'
                f'      <metadata key="object_id" value="{obj_id}"/>\n'
                '      <metadata key="instance_id" value="0"/>\n'
                f'      <metadata key="identify_id" value="{obj_id}"/>\n'
                '    </model_instance>\n'
                '  </plate>\n'
            )

        model_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<model unit="millimeter" xml:lang="en-US" '
            'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
            'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" '
            'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06">\n'
            ' <metadata name="Application">bingrid</metadata>\n'
            ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n'
            ' <resources>\n'
            + "".join(obj_xml)
            + ' </resources>\n'
            f' <build p:UUID="{uuid.uuid4()}">\n'
            + "".join(item_xml)
            + ' </build>\n'
            '</model>\n'
        )
        settings_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<config>\n'
            + "".join(settings_obj)
            + "".join(settings_plate)
            + '</config>\n'
        )
        content_types = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
            ' <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
            ' <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
            '</Types>\n'
        )
        rels = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
            ' <Relationship Target="/3D/3dmodel.model" Id="rel-1" '
            'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n'
            '</Relationships>\n'
        )
        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types)
            zf.writestr("_rels/.rels", rels)
            zf.writestr("3D/3dmodel.model", model_xml)
            zf.writestr("Metadata/model_settings.config", settings_xml)

    @staticmethod
    def _slice_at_z(trimesh, mesh, z: float):
        """Return a copy of ``mesh`` with faces split along the plane z=``z``.

        Keeps the WHOLE closed solid (not a clip): slice once keeping the part
        at or above the plane and once keeping the part at or below it (both
        uncapped), then concatenate. Faces crossing z=``z`` are subdivided along
        the plane; faces already on one side are preserved unchanged.
        """
        upper = trimesh.intersections.slice_mesh_plane(
            mesh, plane_normal=[0, 0, 1], plane_origin=[0, 0, z], cap=False
        )
        lower = trimesh.intersections.slice_mesh_plane(
            mesh, plane_normal=[0, 0, -1], plane_origin=[0, 0, z], cap=False
        )
        return trimesh.util.concatenate([lower, upper])

    @staticmethod
    def _write_painted_3mf(
        out_path: Path,
        vertices,
        faces,
        in_band,
        paint_code: str,
        object_name: str,
    ) -> None:
        """Write the minimal valid Bambu painted ``.3mf`` OPC package.

        Parts written:

        * ``[Content_Types].xml`` / ``_rels/.rels`` — standard OPC plumbing.
        * ``3D/3dmodel.model`` — one object with an inline mesh; in-band
          triangles carry ``paint_color`` = ``paint_code``; one build item.
        * ``Metadata/model_settings.config`` — the object with base
          ``extruder="1"`` and a single part, so the file loads mesh + paint
          without the "invalid config" warning. No print/printer profile is
          written (that is version-sensitive and the user applies their own).
        """
        name_attr = quoteattr(object_name)
        obj_uuid = str(uuid.uuid4())
        part_uuid = str(uuid.uuid4())
        build_uuid = str(uuid.uuid4())
        item_uuid = str(uuid.uuid4())
        face_count = len(faces)

        verts_xml = "".join(
            f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>'
            for x, y, z in vertices
        )
        tri_parts = []
        for i, (v1, v2, v3) in enumerate(faces):
            paint = f' paint_color="{paint_code}"' if bool(in_band[i]) else ""
            tri_parts.append(f'<triangle v1="{v1}" v2="{v2}" v3="{v3}"{paint}/>')
        tris_xml = "".join(tri_parts)

        model_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<model unit="millimeter" xml:lang="en-US" '
            'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
            'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" '
            'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06">\n'
            ' <metadata name="Application">bingrid</metadata>\n'
            ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n'
            ' <resources>\n'
            f'  <object id="1" p:UUID="{obj_uuid}" type="model">\n'
            '   <mesh>\n'
            f'    <vertices>{verts_xml}</vertices>\n'
            f'    <triangles>{tris_xml}</triangles>\n'
            '   </mesh>\n'
            '  </object>\n'
            ' </resources>\n'
            f' <build p:UUID="{build_uuid}">\n'
            f'  <item objectid="1" p:UUID="{item_uuid}" '
            'transform="1 0 0 0 1 0 0 0 1 0 0 0" printable="1"/>\n'
            ' </build>\n'
            '</model>\n'
        )

        settings_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<config>\n'
            '  <object id="1">\n'
            f'    <metadata key="name" value={name_attr}/>\n'
            '    <metadata key="extruder" value="1"/>\n'
            f'    <metadata face_count="{face_count}"/>\n'
            f'    <part id="1" subtype="normal_part" uuid="{part_uuid}">\n'
            f'      <metadata key="name" value={name_attr}/>\n'
            '      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n'
            '    </part>\n'
            '  </object>\n'
            '</config>\n'
        )

        content_types = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
            ' <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
            ' <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
            '</Types>\n'
        )

        rels = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
            ' <Relationship Target="/3D/3dmodel.model" Id="rel-1" '
            'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n'
            '</Relationships>\n'
        )

        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types)
            zf.writestr("_rels/.rels", rels)
            zf.writestr("3D/3dmodel.model", model_xml)
            zf.writestr("Metadata/model_settings.config", settings_xml)
