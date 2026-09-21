"""Selectable output formats, independent of the installed KiCad version."""

from enum import Enum


class KicadVersion(str, Enum):
    legacy = "legacy"
    v10 = "10"


# KiCad 10.0: pcb_io_kicad_sexpr.h and sch_file_versions.h in KiCad's source.
KICAD10_FOOTPRINT_VERSION = 20260206
KICAD10_SYMBOL_VERSION = 20251024


def quote(value: str) -> str:
    """Quote a KiCad string without interpreting user text as S-expressions."""
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'
