from __future__ import annotations

import csv
import io
import re
import xml.etree.ElementTree as ET
from html import escape
from urllib.parse import quote

from app.services import annotation_geometry as geometry
from app.services.annotations import Annotation, AttributeValue

KML_NAMESPACE = "http://www.opengis.net/kml/2.2"
KML_MEDIA_TYPE = "application/vnd.google-earth.kml+xml"
CSV_MEDIA_TYPE = "text/csv; charset=utf-8"

CSV_COLUMNS = (
    "id",
    "title",
    "note",
    "lon",
    "lat",
    "x",
    "y",
    "z",
    "crs",
    "site_id",
    "created_by",
    "created_at",
    "kind",
    "unit",
    "length_2d",
    "length_3d",
    "height_diff",
    "area",
    "perimeter",
    "wkt",
)
# Lines and polygons in Google Earth and QGIS: a visible width and a light fill.
STYLES = {
    "line": ("ff00d4ff", "4"),  # aabbggrr: the yellow of the measure tool
    "polygon": ("ff00d4ff", "3"),
}
POLYGON_FILL = "4000d4ff"
# Points: an annotation is a pink pin, a point saved from the measure tool (attribute
# `measure`) a yellow diamond, as on the app's map.
POINT_ICONS = {
    "annotation-point": ("ff9a3dff", "http://maps.google.com/mapfiles/kml/pushpin/wht-pushpin.png"),
    "measure-point": ("ff00c4ff", "http://maps.google.com/mapfiles/kml/shapes/open-diamond.png"),
}


def _point_style(a: Annotation) -> str:
    return "measure-point" if "measure" in a.attributes else "annotation-point"


_UNSAFE_FILENAME = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|;\s]+')
# Characters XML 1.0 cannot carry at all (escaping does not help).
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _xml(text: str) -> str:
    return _NOT_XML.sub("", text)


def _value_text(value: AttributeValue) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def attribute_columns(annotations: list[Annotation]) -> list[tuple[str, str]]:
    """(attribute key, column name) for the union of the keys, sorted. A key
    that collides with a fixed column is prefixed with `attr_`."""
    taken = set(CSV_COLUMNS)
    columns = []
    for key in sorted({key for a in annotations for key in a.attributes}):
        column = key
        while column in taken:
            column = f"attr_{column}"
        taken.add(column)
        columns.append((key, column))
    return columns


def csv_document(annotations: list[Annotation]) -> bytes:
    """UTF-8 with a byte order mark (so spreadsheet programs read accents),
    one header row, one row per annotation."""
    extra = attribute_columns(annotations)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow([*CSV_COLUMNS, *(column for _, column in extra)])
    for a in annotations:
        m = a.measurements or {}
        writer.writerow(
            [
                a.id,
                a.title,
                a.note,
                repr(a.lon),
                repr(a.lat),
                repr(a.x),
                repr(a.y),
                "" if a.z is None else repr(a.z),
                a.crs,
                a.site_id or "",
                a.created_by,
                a.created_at,
                a.kind,
                m.get("unit", ""),
                *(_number(m.get(name)) for name in ("length2d", "length3d", "heightDiff", "area")),
                _number(m.get("perimeter")),
                geometry.wkt(a.kind, a.vertices()),
                *(_value_text(a.attributes.get(key)) for key, _ in extra),
            ]
        )
    return buffer.getvalue().encode("utf-8-sig")


def _number(value: float | None) -> str:
    return "" if value is None else repr(value)


def _length(value: float | None, unit: str) -> str:
    return "not known (a vertex has no z)" if value is None else f"{value:.2f} {unit}"


def measurement_rows(annotation: Annotation) -> list[tuple[str, str]]:
    """The measurements of a line or polygon as (label, value with unit)."""
    m = annotation.measurements
    if not m:
        return []
    unit = m.get("unit", "m")
    if annotation.kind == "polygon":
        return [
            ("Area (horizontal)", f"{m['area']:.2f} {unit}²"),
            ("Perimeter (horizontal)", _length(m.get("perimeter"), unit)),
            ("Vertices", str(m.get("vertexCount", ""))),
        ]
    rows = [
        ("Length (horizontal)", _length(m.get("length2d"), unit)),
        ("Length (3D)", _length(m.get("length3d"), unit)),
    ]
    if m.get("heightDiff") is not None:
        rows.append(("Height difference", f"{m['heightDiff']:+.2f} {unit}"))
    for index, segment in enumerate(m.get("segments") or [], start=1):
        text = _length(segment.get("length2d"), unit)
        if segment.get("dz") is not None:
            text += f", Δz {segment['dz']:+.2f} {unit}, slope {segment['slopeDeg']:.1f}°"
        rows.append((f"Segment {index}", text))
    return rows


def _description(annotation: Annotation) -> str:
    """An HTML balloon. User text is HTML-escaped here; the XML writer escapes
    the whole string again, which Google Earth undoes before rendering."""
    a = annotation
    where = "first vertex " if a.kind != "point" else ""
    rows = [
        *measurement_rows(a),
        (f"{where}lon, lat (WGS84)", f"{a.lon:.7f}, {a.lat:.7f}"),
        (f"{where}x, y (in {a.crs})", f"{a.x:.3f}, {a.y:.3f}"),
        (f"{where}z (in {a.crs})", "not set" if a.z is None else f"{a.z:.3f}"),
        *((key, _value_text(value)) for key, value in sorted(a.attributes.items())),
    ]
    if a.site_id:
        rows.append(("Site", a.site_id))
    rows.append(("Created", f"by {a.created_by} at {a.created_at}"))
    note = f"<p>{escape(a.note).replace(chr(10), '<br>')}</p>" if a.note else ""
    table = "".join(
        f'<tr><th align="left">{escape(label)}</th><td>{escape(value)}</td></tr>'
        for label, value in rows
    )
    return f"{note}<table>{table}</table>"


def _data(parent: ET.Element, name: str, value: str) -> None:
    data = ET.SubElement(parent, f"{{{KML_NAMESPACE}}}Data", name=name)
    ET.SubElement(data, f"{{{KML_NAMESPACE}}}value").text = _xml(value)


def kml_document(project_name: str, annotations: list[Annotation]) -> bytes:
    """KML 2.2: one Placemark per annotation at its picked height (`absolute`), or
    clamped to the ground when it has none; the height is also in the description
    and in ExtendedData `z`."""
    ns = f"{{{KML_NAMESPACE}}}"
    ET.register_namespace("", KML_NAMESPACE)
    root = ET.Element(f"{ns}kml")
    document = ET.SubElement(root, f"{ns}Document")
    ET.SubElement(document, f"{ns}name").text = _xml(project_name)
    kinds = {a.kind for a in annotations}
    for kind, (color, width) in STYLES.items():
        if kind not in kinds:
            continue
        style = ET.SubElement(document, f"{ns}Style", id=f"measure-{kind}")
        line_style = ET.SubElement(style, f"{ns}LineStyle")
        ET.SubElement(line_style, f"{ns}color").text = color
        ET.SubElement(line_style, f"{ns}width").text = width
        if kind == "polygon":
            poly_style = ET.SubElement(style, f"{ns}PolyStyle")
            ET.SubElement(poly_style, f"{ns}color").text = POLYGON_FILL
    point_styles = {_point_style(a) for a in annotations if a.kind == "point"}
    for style_id, (color, href) in POINT_ICONS.items():
        if style_id not in point_styles:
            continue
        style = ET.SubElement(document, f"{ns}Style", id=style_id)
        icon_style = ET.SubElement(style, f"{ns}IconStyle")
        ET.SubElement(icon_style, f"{ns}color").text = color
        icon = ET.SubElement(icon_style, f"{ns}Icon")
        ET.SubElement(icon, f"{ns}href").text = href
    extra = attribute_columns(annotations)
    for a in annotations:
        placemark = ET.SubElement(document, f"{ns}Placemark", id=a.id)
        ET.SubElement(placemark, f"{ns}name").text = _xml(a.title)
        ET.SubElement(placemark, f"{ns}description").text = _xml(_description(a))
        style_url = f"#measure-{a.kind}" if a.kind != "point" else f"#{_point_style(a)}"
        ET.SubElement(placemark, f"{ns}styleUrl").text = style_url
        extended = ET.SubElement(placemark, f"{ns}ExtendedData")
        m = a.measurements or {}
        for name, value in (
            ("id", a.id),
            ("kind", a.kind),
            ("x", repr(a.x)),
            ("y", repr(a.y)),
            ("z", "" if a.z is None else repr(a.z)),
            ("crs", a.crs),
            ("site_id", a.site_id or ""),
            ("created_by", a.created_by),
            ("created_at", a.created_at),
            *(
                (column, _number(m.get(key)))
                for column, key in (
                    ("length_2d", "length2d"),
                    ("length_3d", "length3d"),
                    ("height_diff", "heightDiff"),
                    ("area", "area"),
                    ("perimeter", "perimeter"),
                )
                if a.kind != "point"
            ),
            *((("unit", m.get("unit", "")),) if a.kind != "point" else ()),
        ):
            _data(extended, name, value)
        for key, column in extra:
            if key in a.attributes:
                _data(extended, column, _value_text(a.attributes[key]))
        _geometry(placemark, a)
    ET.indent(root)
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True) + b"\n"


def _coordinates(points: list[tuple[float, float, float | None]], absolute: bool) -> str:
    return " ".join(
        f"{lon:.9f},{lat:.9f},{_height(z) if absolute else 0}" for lon, lat, z in points
    )


def _height(z: float | None) -> str:
    return f"{z:.3f}".rstrip("0").rstrip(".") if z is not None else "0"


def _set_altitude(element: ET.Element, absolute: bool, extrude: bool = False) -> None:
    """Heights from the point cloud are above the survey's vertical datum (AHD, NZVD2016…),
    close to the mean sea level Google Earth uses for `absolute`. Without a height the shape
    is draped on Google Earth's terrain."""
    ns = f"{{{KML_NAMESPACE}}}"
    if absolute:
        if extrude:
            # A thin line down to the ground shows where a raised point stands.
            ET.SubElement(element, f"{ns}extrude").text = "1"
        ET.SubElement(element, f"{ns}altitudeMode").text = "absolute"
    else:
        ET.SubElement(element, f"{ns}tessellate").text = "1"
        ET.SubElement(element, f"{ns}altitudeMode").text = "clampToGround"


def _geometry(placemark: ET.Element, a: Annotation) -> None:
    """Point, LineString or Polygon in lon,lat,height order: at the picked heights
    (`absolute`) when every vertex has one, else clamped to the ground."""
    ns = f"{{{KML_NAMESPACE}}}"
    if a.kind == "point" or not a.lonlat:
        absolute = a.z is not None
        point = ET.SubElement(placemark, f"{ns}Point")
        if absolute:
            _set_altitude(point, True, extrude=True)
        else:
            ET.SubElement(point, f"{ns}altitudeMode").text = "clampToGround"
        ET.SubElement(point, f"{ns}coordinates").text = _coordinates(
            [(a.lon, a.lat, a.z)], absolute
        )
        return
    heights = [v[2] for v in a.vertices()]
    if len(heights) != len(a.lonlat):
        heights = [None] * len(a.lonlat)
    vertices = [
        (float(lon), float(lat), z) for (lon, lat), z in zip(a.lonlat, heights, strict=True)
    ]
    absolute = all(z is not None for _, _, z in vertices)
    if a.kind == "line":
        line = ET.SubElement(placemark, f"{ns}LineString")
        _set_altitude(line, absolute)
        ET.SubElement(line, f"{ns}coordinates").text = _coordinates(vertices, absolute)
        return
    flat = [(lon, lat) for lon, lat, _ in vertices]
    ring = vertices if geometry.counter_clockwise(flat) == flat else vertices[::-1]
    polygon = ET.SubElement(placemark, f"{ns}Polygon")
    _set_altitude(polygon, absolute)
    outer = ET.SubElement(polygon, f"{ns}outerBoundaryIs")
    linear_ring = ET.SubElement(outer, f"{ns}LinearRing")
    ET.SubElement(linear_ring, f"{ns}coordinates").text = _coordinates([*ring, ring[0]], absolute)


def content_disposition(project_name: str, extension: str) -> str:
    """`attachment` with `pce_<project>_annotations.<ext>`: separators, quotes and
    control characters become `_`; non-ASCII names also get `filename*`."""
    stem = _UNSAFE_FILENAME.sub("_", project_name).strip("._") or "project"
    filename = f"pce_{stem[:100]}_annotations.{extension}"
    ascii_name = filename.encode("ascii", "replace").decode("ascii").replace("?", "_")
    header = f'attachment; filename="{ascii_name}"'
    if ascii_name != filename:
        header += f"; filename*=UTF-8''{quote(filename, safe='')}"
    return header
