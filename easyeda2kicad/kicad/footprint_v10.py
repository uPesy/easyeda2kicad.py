"""KiCad 10 footprint serialization from the shared converted geometry."""

from __future__ import annotations

from math import cos, radians, sin

from .._version import __version__
from .format_version import KICAD10_FOOTPRINT_VERSION, quote
from .parameters_kicad_footprint import KiFootprint, KiFootprintArc


def arc_points(arc: KiFootprintArc) -> tuple[tuple[float, float], ...]:
    """Convert legacy center/start/signed-sweep arcs to start/mid/end points."""
    cx, cy = arc.start_x, arc.start_y
    dx, dy = arc.end_x - cx, arc.end_y - cy

    def point(fraction: float) -> tuple[float, float]:
        angle = radians(arc.angle * fraction)
        return cx + dx * cos(angle) - dy * sin(angle), cy + dx * sin(angle) + dy * cos(
            angle
        )

    return (arc.end_x, arc.end_y), point(0.5), point(1.0)


def _line(x1: float, y1: float, x2: float, y2: float, width: float, layer: str) -> str:
    return (
        f"  (fp_line (start {x1:.6f} {y1:.6f}) (end {x2:.6f} {y2:.6f})"
        f" (stroke (width {width:.6f}) (type solid)) (layer {quote(layer)}))"
    )


def _property(name: str, value: str, y: float = 0, hidden: bool = True) -> str:
    layer = "F.SilkS" if name == "Reference" else "F.Fab"
    hide = " (hide yes)" if hidden else ""
    return (
        f"  (property {quote(name)} {quote(value)} (at 0 {y:.6f} 0)"
        f" (layer {quote(layer)}){hide}"
        " (effects (font (size 1 1) (thickness 0.15))))"
    )


def serialize_footprint(
    ki: KiFootprint, model_3d_path: str, model_3d_extension: str = "wrl"
) -> str:
    lines = [
        f"(footprint {quote(ki.info.name)}",
        f"  (version {KICAD10_FOOTPRINT_VERSION})",
        '  (generator "easyeda2kicad")',
        f"  (generator_version {quote(__version__)})",
        '  (layer "F.Cu")',
    ]
    if ki.info.description:
        lines.append(f"  (descr {quote(ki.info.description)})")
    if ki.info.fp_type:
        lines.append(
            f"  (attr {'smd' if ki.info.fp_type == 'smd' else 'through_hole'})"
        )
    y_low = min((pad.pos_y for pad in ki.pads), default=0)
    y_high = max((pad.pos_y for pad in ki.pads), default=0)
    lines.extend(
        [
            _property("Reference", "REF**", y_low - 4, hidden=False),
            _property("Value", ki.info.name, y_high + 4, hidden=False),
            _property("Datasheet", ""),
            _property("Description", ki.info.description),
            '  (fp_text user "${REFERENCE}" (at 0 0) (layer "F.Fab")'
            " (effects (font (size 1 1) (thickness 0.15))))",
        ]
    )
    for name, value in (
        ("LCSC Part", ki.info.lcsc_id),
        ("Manufacturer", ki.info.manufacturer),
        ("MPN", ki.info.mpn),
    ):
        if value:
            lines.append(_property(name, value))

    for track in ki.tracks + ki.rectangles:
        for x1, y1, x2, y2 in zip(
            track.points_start_x,
            track.points_start_y,
            track.points_end_x,
            track.points_end_y,
        ):
            lines.append(_line(x1, y1, x2, y2, track.stroke_width, track.layers))

    for pad in ki.pads:
        layers = " ".join(quote(layer) for layer in pad.layers.split())
        lines.extend(
            [
                f"  (pad {quote(pad.number)} {pad.type} {pad.shape}",
                f"    (at {pad.pos_x:.6f} {pad.pos_y:.6f} {pad.orientation:.6f})",
                f"    (size {pad.width:.6f} {pad.height:.6f}) (layers {layers})",
            ]
        )
        if pad.drill:
            lines.append(f"    {pad.drill}")
        if pad.type in ("thru_hole", "np_thru_hole"):
            lines.append("    (remove_unused_layers no)")
        if pad.shape == "custom":
            if not pad.polygon_points:
                raise ValueError(f"Custom pad {pad.number!r} has no polygon points")
            points = " ".join(f"(xy {x:.6f} {y:.6f})" for x, y in pad.polygon_points)
            lines.extend(
                [
                    "    (options (clearance outline) (anchor rect))",
                    # Pad primitives still use width/fill, unlike footprint graphics.
                    f"    (primitives (gr_poly (pts {points}) (width 0.1) (fill yes)))",
                ]
            )
        lines.append("  )")

    for hole in ki.holes:
        lines.append(
            f'  (pad "" thru_hole circle (at {hole.pos_x:.6f} {hole.pos_y:.6f})'
            f" (size {hole.size:.6f} {hole.size:.6f}) (drill {hole.size:.6f})"
            ' (layers "*.Cu" "*.Mask") (remove_unused_layers no))'
        )
    for via in ki.vias:
        lines.append(
            f'  (pad "" thru_hole circle (at {via.pos_x:.6f} {via.pos_y:.6f})'
            f" (size {via.diameter:.6f} {via.diameter:.6f}) (drill {via.size:.6f})"
            ' (layers "*.Cu" "*.Paste" "*.Mask") (remove_unused_layers no))'
        )
    for circle in ki.circles:
        lines.append(
            f"  (fp_circle (center {circle.cx:.6f} {circle.cy:.6f})"
            f" (end {circle.end_x:.6f} {circle.end_y:.6f})"
            f" (stroke (width {circle.stroke_width:.6f}) (type solid))"
            f" (fill no) (layer {quote(circle.layers)}))"
        )
    for arc in ki.arcs:
        start, mid, end = arc_points(arc)
        lines.append(
            f"  (fp_arc (start {start[0]:.6f} {start[1]:.6f})"
            f" (mid {mid[0]:.6f} {mid[1]:.6f}) (end {end[0]:.6f} {end[1]:.6f})"
            f" (stroke (width {arc.stroke_width:.6f}) (type solid))"
            f" (layer {quote(arc.layers)}))"
        )
    for text in ki.texts:
        hide = " (hide yes)" if text.display else ""
        lines.append(
            f"  (fp_text user {quote(text.text)}"
            f" (at {text.pos_x:.6f} {text.pos_y:.6f} {text.orientation:.6f})"
            f" (layer {quote(text.layers)}){hide}"
            f" (effects (font (size {text.font_size:.6f} {text.font_size:.6f})"
            f" (thickness {text.thickness:.6f})) (justify left{text.mirror})))"
        )
    for region in ki.solid_regions:
        if region.layer == "F.CrtYd":
            for (x1, y1), (x2, y2) in zip(region.points, region.points[1:]):
                lines.append(_line(x1, y1, x2, y2, 0.05, region.layer))
        else:
            points = " ".join(f"(xy {x:.6f} {y:.6f})" for x, y in region.points)
            lines.append(
                f"  (fp_poly (pts {points}) (stroke (width 0) (type solid))"
                f" (fill yes) (layer {quote(region.layer)}))"
            )
    if ki.model_3d is not None:
        model = ki.model_3d
        path = f"{model_3d_path}/{model.name}.{model_3d_extension}"
        pos, rot = model.translation, model.rotation
        lines.append(
            f"  (model {quote(path)}"
            f" (offset (xyz {pos.x:.6f} {pos.y:.6f} {pos.z:.6f}))"
            f" (scale (xyz 1 1 1)) (rotate (xyz {rot.x:.6f} {rot.y:.6f} {rot.z:.6f})))"
        )
    lines.extend(["  (embedded_fonts no)", ")", ""])
    return "\n".join(lines)
