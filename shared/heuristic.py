"""Indexing heuristic of this stream; `faire index` loads it from the stream's history.

Each top-level entry of the received directory is one item (a session folder or file).
Settings come from `heuristic.yml` next to this file, rendered from the template answers:

- `item_pattern`: regex the item's identifier must fully match; its named groups are the
  sample entities of the ma-DMP, plus optional `instrument` and `pilot` groups;
- `entities_from`: identifier matched by `item_pattern`: `name` (the item name) or `dicom`
  (the value of DICOM tag `dicom_entities_tag` in the item's first readable DICOM file);
- `instrument_from`: `dicom` (DICOM headers, formatted with `dicom_instrument_format`),
  `name` (the `instrument` group) or `single` (always `single_instrument`);
- `place_format`: path of the item in the stream instance, formatted with its entities.
"""

import functools
import re
from pathlib import Path

import yaml

CONFIG = yaml.safe_load(Path(__file__).with_name("heuristic.yml").read_text())
ITEM_PATTERN = re.compile(CONFIG["item_pattern"])
NOT_ENTITIES = ("instrument", "pilot")


def _clean(value: str) -> str:
    """Identifier-safe value: letters, digits and '-' only."""
    return re.sub(r"[^A-Za-z0-9-]", "", str(value))


def _needed_tags() -> list[str]:
    """DICOM tags the heuristic reads, per its settings."""
    tags = []
    if CONFIG.get("entities_from", "name") == "dicom":
        tags.append(CONFIG["dicom_entities_tag"])
    if CONFIG["instrument_from"] == "dicom":
        tags += re.findall(r"{(\w+)}", CONFIG["dicom_instrument_format"])
    return tags


@functools.cache
def _dicom_header(item: Path):
    """Header of the item's first DICOM file carrying every needed tag (pixel data not read).

    Files that are not DICOM, and DICOM files lacking a needed tag (DICOMDIR, reports,
    secondary captures), are skipped.
    """
    try:
        import pydicom
    except ImportError as exc:
        raise RuntimeError("reading DICOM headers needs pydicom where `faire index` runs") from exc
    tags = _needed_tags()
    files = [item] if item.is_file() else sorted(p for p in item.rglob("*") if p.is_file())
    for path in files:
        try:
            header = pydicom.dcmread(path, stop_before_pixels=True)
        except Exception:  # not a DICOM file
            continue
        if all(str(getattr(header, tag, "") or "").strip() for tag in tags):
            return header
    raise ValueError(f"{item.name!r} holds no DICOM file with the tags {', '.join(tags)}")


def _identifier(item: Path) -> str:
    """What `item_pattern` is matched against."""
    if CONFIG.get("entities_from", "name") == "dicom":
        tag = CONFIG["dicom_entities_tag"]
        return str(getattr(_dicom_header(item), tag)).strip()
    return item.name


def _match(item: Path) -> re.Match:
    identifier = _identifier(item)
    match = ITEM_PATTERN.fullmatch(identifier)
    if match is None:
        where = "" if identifier == item.name else f" ({item.name})"
        raise ValueError(f"{identifier!r}{where} does not match {ITEM_PATTERN.pattern!r}")
    return match


def _dicom_instrument(item: Path) -> str:
    template = CONFIG["dicom_instrument_format"]
    header = _dicom_header(item)
    fields = {name: _clean(getattr(header, name, ""))
              for name in re.findall(r"{(\w+)}", template)}
    return template.format(**fields)


def instrument(item: Path) -> str:
    """Identifier of the instrument that produced the item, as declared in the ma-DMP."""
    source = CONFIG["instrument_from"]
    if source == "dicom":
        return _dicom_instrument(item)
    if source == "name":
        return _clean(_match(item).group("instrument"))
    return CONFIG["single_instrument"]


def entities(item: Path) -> dict[str, str]:
    """Sample entities of the item, from the named groups of the item pattern."""
    groups = _match(item).groupdict()
    return {k: v for k, v in groups.items() if k not in NOT_ENTITIES and v is not None}


def place(item: Path, entities: dict[str, str]) -> str:
    """Path of the item inside the stream instance."""
    return CONFIG["place_format"].format(**entities)


def pilot(item: Path, entities: dict[str, str]) -> bool:
    """True when the `pilot` group of the item pattern matched."""
    return "pilot" in ITEM_PATTERN.groupindex and _match(item).group("pilot") is not None
