"""Format selection and native KiCad parser regression checks.

Set KICAD_CLI and KICAD_PYTHON to enable native KiCad 10 integration checks.
The Python interpreter must provide pcbnew. All output is temporary.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import subprocess
from typing import Any

import pytest

from easyeda2kicad.__main__ import get_parser, main
from easyeda2kicad.easyeda.easyeda_api import EasyedaApi
from easyeda2kicad.easyeda.parameters_easyeda import (
    EeFootprint,
    EeFootprintBbox,
    EeFootprintInfo,
)
from easyeda2kicad.kicad.export_kicad_footprint import ExporterFootprintKicad
from easyeda2kicad.kicad.footprint_v10 import arc_points, serialize_footprint
from easyeda2kicad.kicad.format_version import quote
from easyeda2kicad.kicad.parameters_kicad_footprint import (
    Ki3dModel,
    Ki3dModelBase,
    KiFootprint,
    KiFootprintArc,
    KiFootprintCircle,
    KiFootprintHole,
    KiFootprintInfo,
    KiFootprintPad,
    KiFootprintRectangle,
    KiFootprintSolidRegion,
    KiFootprintText,
    KiFootprintTrack,
    KiFootprintVia,
)


@pytest.fixture
def cad_data() -> dict[str, Any]:
    return {
        "lcsc": {"number": "C123", "url": "https://example.com/datasheet.pdf"},
        "description": "Test component",
        "SMT": True,
        "dataStr": {
            "BBox": {"x": 0, "y": 0, "width": 10, "height": 10},
            "head": {
                "x": 0,
                "y": 0,
                "c_para": {"name": "TestPart", "pre": "U", "package": "TestFootprint"},
            },
            "shape": [],
        },
        "packageDetail": {
            "title": "TestFootprint",
            "dataStr": {
                "head": {"x": 0, "y": 0, "c_para": {"package": "TestFootprint"}},
                "shape": [
                    "PAD~RECT~0~0~4~4~1~~1~0~~0~p1~0~~Y~0",
                    "PAD~POLYGON~10~0~4~4~1~~2~0~8 -2 12 -2 12 2 8 2~45~p2~0~~Y~0",
                ],
            },
        },
    }


@pytest.fixture
def mock_api(monkeypatch: pytest.MonkeyPatch, cad_data: dict[str, Any]) -> None:
    monkeypatch.setattr(
        EasyedaApi, "get_cad_data_of_component", lambda *a, **kw: cad_data
    )


def test_cli_default_and_invalid_version(tmp_path: Path) -> None:
    assert get_parser().parse_args(["--lcsc_id", "C123"]).kicad_version == "10"
    assert (
        main(
            [
                "--lcsc_id",
                "C123",
                "--symbol",
                "--kicad-version",
                "11",
                "--output",
                str(tmp_path / "lib"),
            ]
        )
        == 2
    )
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "version,symbol_version,root",
    [
        (None, 20251024, "footprint"),
        ("legacy", 20211014, "module"),
        ("10", 20251024, "footprint"),
    ],
)
def test_cli_output_and_overwrite(
    tmp_path: Path, mock_api: None, version: str | None, symbol_version: int, root: str
) -> None:
    output = tmp_path / "lib"
    args = [
        "--lcsc_id",
        "C123",
        "--symbol",
        "--footprint",
        "--output",
        str(output),
    ]
    if version is not None:
        args.extend(["--kicad-version", version])
    assert main(args) == 0
    sym = output.with_suffix(".kicad_sym")
    fp = output.with_suffix(".pretty") / "TestFootprint.kicad_mod"
    assert f"(version {symbol_version})" in sym.read_text()
    assert fp.read_text().startswith(f"({root} ")
    before = sym.read_bytes(), fp.read_bytes()
    assert main(args) == 1
    assert (sym.read_bytes(), fp.read_bytes()) == before
    assert main(args + ["--overwrite"]) == 0
    assert sym.read_text().count('(symbol "TestPart"') == 1
    if version in (None, "10"):
        assert "(version 20260206)" in fp.read_text()
        assert '(property "Reference"' in fp.read_text()
        assert "(fill yes)" in fp.read_text()
        assert "(id " not in sym.read_text()
        assert "(hide yes)" in sym.read_text()


@pytest.mark.parametrize("old_version", [20211014, 20241209, 99991231, None])
def test_cli_rejects_mixed_symbol_formats_before_api_or_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, old_version: int | None
) -> None:
    lib = tmp_path / "lib.kicad_sym"
    lib.write_text(
        f"(kicad_symbol_lib (version {old_version}))"
        if old_version
        else "(kicad_symbol_lib)"
    )
    original = lib.read_bytes()

    def no_network(*args: Any, **kwargs: Any) -> None:
        pytest.fail("Format mismatch should fail before downloading")

    monkeypatch.setattr(EasyedaApi, "get_cad_data_of_component", no_network)
    assert (
        main(
            [
                "--lcsc_id",
                "C123",
                "--full",
                "--output",
                str(lib),
                "--overwrite",
            ]
        )
        == 1
    )
    assert lib.read_bytes() == original
    assert list(tmp_path.iterdir()) == [lib]


def test_legacy_auto_detects_existing_modern_symbol_library(
    tmp_path: Path, mock_api: None
) -> None:
    args = ["--lcsc_id", "C123", "--symbol", "--output", str(tmp_path / "lib")]
    assert main(args + ["--kicad-version", "10"]) == 0
    assert main(args + ["--kicad-version", "legacy", "--overwrite"]) == 0
    assert "(version 20251024)" in (tmp_path / "lib.kicad_sym").read_text()


def test_symbol_escaping_survives_overwrite(tmp_path: Path, mock_api: None) -> None:
    value = 'quoted "text" \\ path\nnext line'
    args = [
        "--lcsc_id",
        "C123",
        "--symbol",
        "--output",
        str(tmp_path / "lib"),
        "--kicad-version",
        "10",
        "--custom-field",
        f"Notes:{value}",
    ]
    assert main(args) == 0
    assert main(args + ["--overwrite"]) == 0
    assert quote(value) in (tmp_path / "lib.kicad_sym").read_text()


@pytest.mark.parametrize("sweep", [90, -90, 270, -270, 180, -180])
def test_arc_geometry(sweep: float) -> None:
    arc = KiFootprintArc(3, -2, 5, -2, sweep, "F.SilkS", 0.1)
    start, mid, end = arc_points(arc)
    assert start == (5, -2)
    for pt in (start, mid, end):
        assert math.hypot(pt[0] - 3, pt[1] + 2) == pytest.approx(2)
    assert mid == pytest.approx(
        (
            3 + 2 * math.cos(math.radians(sweep / 2)),
            -2 + 2 * math.sin(math.radians(sweep / 2)),
        )
    )
    assert end == pytest.approx(
        (3 + 2 * math.cos(math.radians(sweep)), -2 + 2 * math.sin(math.radians(sweep)))
    )


@pytest.fixture
def footprint() -> KiFootprint:
    custom = KiFootprintPad(
        "smd",
        "custom",
        2,
        0,
        0.005,
        0.005,
        "F.Cu F.Paste F.Mask",
        "2",
        "",
        0,
        "(primitives (gr_poly (pts (xy -1 -1) (xy 1 -1) (xy 1 1) (xy -1 1)) (width 0.1)))",
        [(-1, -1), (1, -1), (1, 1), (-1, 1)],
    )
    return KiFootprint(
        info=KiFootprintInfo(
            "TestFootprint", "smd", "C123", "Manufacturer", "MPN", "Description"
        ),
        model_3d=Ki3dModel("test", Ki3dModelBase(1, 2, 3), Ki3dModelBase(90, 180, 270)),
        pads=[
            KiFootprintPad(
                "smd", "rect", 0, 0, 1, 2, "F.Cu F.Paste F.Mask", "1", "", 90, ""
            ),
            custom,
            KiFootprintPad(
                "thru_hole",
                "oval",
                4,
                0,
                1,
                2,
                "*.Cu *.Mask",
                "3",
                "(drill oval 0.5 1)",
                90,
                "",
            ),
        ],
        tracks=[KiFootprintTrack([0], [0], [1], [1], 0.1, "F.SilkS")],
        rectangles=[KiFootprintRectangle([0], [0], [2], [0], 0.1, "B.SilkS")],
        circles=[KiFootprintCircle(0, 3, 1, 3, "F.SilkS", 0.1)],
        arcs=[
            KiFootprintArc(3, -2, 5, -2, sweep, "F.SilkS", 0.1)
            for sweep in (90, -90, 270, -270)
        ],
        holes=[KiFootprintHole(6, 0, 1)],
        vias=[KiFootprintVia(8, 0, 0.5, 1)],
        texts=[KiFootprintText(0, 5, 90, "Test", "B.Fab", 1, 0.1, " hide", " mirror")],
        solid_regions=[
            KiFootprintSolidRegion("F.SilkS", [(0, 0), (1, 0), (1, 1)]),
            KiFootprintSolidRegion("F.CrtYd", [(0, 0), (1, 0), (1, 1), (0, 0)]),
        ],
    )


def test_modern_fields_and_model_path(footprint: KiFootprint) -> None:
    footprint.info.description = 'A "quoted" description\\path\nline'
    footprint.texts[0].text = 'Test "quoted" text'
    content = serialize_footprint(footprint, "${KIPRJMOD}/models", "step")
    assert quote(footprint.info.description) in content
    assert quote(footprint.texts[0].text) in content
    assert '(model "${KIPRJMOD}/models/test.step"' in content
    assert '(fp_text user "${REFERENCE}"' in content
    assert "(remove_unused_layers no)" in content
    assert '(layer "B.Fab") (hide yes)' in content


def test_padless_and_invalid_custom_footprint(footprint: KiFootprint) -> None:
    footprint.pads[1].polygon_points = []
    with pytest.raises(ValueError, match="no polygon points"):
        serialize_footprint(footprint, "models")
    footprint.pads = []
    assert '(property "Reference" "REF**" (at 0 -4.000000 0)' in serialize_footprint(
        footprint, "models"
    )


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(  # noqa: S603 -- explicit local test executables; no shell
        command, capture_output=True, text=True, timeout=60, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result


def test_native_symbol_parser(tmp_path: Path, mock_api: None) -> None:
    cli = os.environ.get("KICAD_CLI")
    if not cli:
        pytest.skip("Set KICAD_CLI to a KiCad 10 kicad-cli executable")
    args = [
        "--lcsc_id",
        "C123",
        "--symbol",
        "--kicad-version",
        "10",
        "--output",
        str(tmp_path / "lib"),
        "--custom-field",
        'Notes:Quotes "and" \\ paths',
    ]
    assert main(args) == 0
    assert main(args + ["--overwrite"]) == 0
    _run(
        [
            cli,
            "sym",
            "export",
            "svg",
            "-o",
            str(tmp_path / "svg"),
            str(tmp_path / "lib.kicad_sym"),
        ]
    )
    assert list((tmp_path / "svg").glob("*.svg"))


def test_native_footprint_parser_and_geometry(
    tmp_path: Path, footprint: KiFootprint
) -> None:
    python = os.environ.get("KICAD_PYTHON")
    if not python:
        pytest.skip("Set KICAD_PYTHON to a KiCad 10 Python interpreter with pcbnew")
    empty = EeFootprint(EeFootprintInfo("Test", "smd", ""), EeFootprintBbox(0, 0), None)
    for version in ("legacy", "10"):
        exporter = ExporterFootprintKicad(empty, version)
        exporter.output = footprint
        exporter.export(
            str(tmp_path / f"{version}.pretty" / "TestFootprint.kicad_mod"),
            "${KIPRJMOD}/models",
        )
    script = """
import json, sys, pcbnew
assert pcbnew.Version().startswith("10.")
results = []
for version in ("legacy", "10"):
    fp = pcbnew.FootprintLoad(sys.argv[1] + "/" + version + ".pretty", "TestFootprint")
    assert fp is not None
    pads = sorted((p.GetNumber(), p.GetShape(), p.GetPosition().x, p.GetPosition().y,
                   p.GetSize().x, p.GetSize().y, p.GetDrillSize().x, p.GetDrillSize().y,
                   p.GetOrientationDegrees()) for p in fp.Pads())
    arcs = []
    for item in fp.GraphicalItems():
        if isinstance(item, pcbnew.PCB_SHAPE) and item.GetShape() == pcbnew.SHAPE_T_ARC:
            endpoints = sorted([(item.GetStart().x, item.GetStart().y), (item.GetEnd().x, item.GetEnd().y)])
            arcs.append([endpoints, (item.GetArcMid().x, item.GetArcMid().y), item.GetArcAngle().AsDegrees()])
    assert len(pads) == 5
    assert len(arcs) == 4
    custom = next(p for p in fp.Pads() if p.GetNumber() == "2")
    assert custom.GetShape() == pcbnew.PAD_SHAPE_CUSTOM
    custom_area = custom.GetCustomShapeAsPolygon(pcbnew.F_Cu).Area()
    assert custom_area > 4e12  # filled 2x2 mm polygon plus 0.1 mm stroke
    assert len(fp.Models()) == 1
    assert fp.GetReference() == "REF**"
    assert fp.GetValue() == "TestFootprint"
    results.append({"pads": pads, "arcs": sorted(arcs), "custom_area": custom_area})
print(json.dumps(results))
"""
    result = json.loads(_run([python, "-c", script, str(tmp_path)]).stdout)
    assert result[0] == result[1]
