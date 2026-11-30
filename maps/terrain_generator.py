"""Generate a projected pilot grid from geographic layers and compare it with Map 8."""
import argparse
import json
import os
from collections import Counter
from math import asinh, asin, atan2, cos, degrees, floor, hypot, pi, radians, sin, sqrt, tan
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage, QImageReader, QPainter, QPainterPath, QPen, QPolygonF

from audit_tools.campaign_review import campaign_cells
from audit_tools.terrain import region_for
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import hex_center, hex_vertices, printed_hex_number
from maps.mapping_fields import terrain_component_verified
from maps.generated_map_art import render_generated_map, render_style_sheet
from maps.generated_transport import transport_plan

ROOT = Path(__file__).resolve().parents[1]
EARTH_RADIUS_M = 6_371_008.8


def local_projection(origin):
    """Return forward and inverse spherical azimuthal equidistant transforms."""
    lon0, lat0 = map(radians, origin)
    def forward(coordinate):
        lon, lat = map(radians, coordinate)
        dl = lon - lon0
        x = cos(lat) * sin(dl)
        y = cos(lat0) * sin(lat) - sin(lat0) * cos(lat) * cos(dl)
        length = hypot(x, y)
        central = atan2(length, sin(lat0) * sin(lat) + cos(lat0) * cos(lat) * cos(dl))
        scale = EARTH_RADIUS_M * central / length if length else EARTH_RADIUS_M
        return x * scale, y * scale

    def inverse(point):
        x, y = point
        distance = hypot(x, y)
        if not distance:
            return tuple(origin)
        central = distance / EARTH_RADIUS_M
        lat = asin(sin(lat0) * cos(central) + y * sin(central) * cos(lat0) / distance)
        lon = lon0 + atan2(x * sin(central),
                           distance * cos(lat0) * cos(central) - y * sin(lat0) * sin(central))
        return degrees(lon), degrees(lat)
    return forward, inverse


def fit_artwork(anchors, forward):
    """Fit scale, rotation and translation with pixel y pointing south."""
    if len(anchors) < 2:
        raise ValueError("At least two artwork anchors are required.")
    pixels = [complex(a["pixel"][0], -a["pixel"][1]) for a in anchors]
    ground = [complex(*forward(a["lonlat"])) for a in anchors]
    pc, gc = sum(pixels) / len(pixels), sum(ground) / len(ground)
    variance = sum(abs(p - pc) ** 2 for p in pixels)
    if not variance:
        raise ValueError("Artwork anchors must use distinct pixels.")
    factor = sum((p - pc).conjugate() * (g - gc) for p, g in zip(pixels, ground)) / variance
    residuals = [round(abs(gc + (p - pc) * factor - g)) for p, g in zip(pixels, ground)]
    return pc, gc, factor, residuals


def polygon_path(rings, transform):
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.OddEvenFill)
    for ring in rings:
        path.addPolygon(QPolygonF([QPointF(*transform(point)) for point in ring]))
        path.closeSubpath()
    return path


def geography(path, transform, *, merge=True):
    """Build a union of GeoJSON polygons, retaining holes within each polygon."""
    data = json.loads(path.read_text(encoding="utf-8"))
    result = QPainterPath()
    for feature in data["features"]:
        geometry = feature["geometry"]
        if geometry["type"] == "Polygon":
            polygons = [geometry["coordinates"]]
        elif geometry["type"] == "MultiPolygon":
            polygons = geometry["coordinates"]
        else:
            raise ValueError(f"Expected land polygons in {path}.")
        for rings in polygons:
            polygon = polygon_path(rings, transform)
            if merge:
                result = result.united(polygon)
            else:
                result.addPath(polygon)
    return result


def interior_samples(polygon, resolution):
    """Sample the hex area uniformly in projected space."""
    bounds = polygon.boundingRect()
    for row in range(resolution):
        for column in range(resolution):
            point = QPointF(bounds.left() + (column + .5) * bounds.width() / resolution,
                            bounds.top() + (row + .5) * bounds.height() / resolution)
            if polygon.contains(point):
                yield point


def covered_fraction(samples, layer):
    return sum(layer.contains(point) for point in samples) / len(samples)


class TerrariumElevation:
    def __init__(self, directory, zoom):
        self.directory = directory
        self.scale = 256 * 2**zoom
        self.tiles = {}

    def at(self, lonlat):
        lon, lat = lonlat
        x = floor((lon + 180) / 360 * self.scale)
        y = floor((1 - asinh(tan(radians(lat))) / pi) / 2 * self.scale)
        tx, ix = divmod(x, 256)
        ty, iy = divmod(y, 256)
        if (tx, ty) not in self.tiles:
            self.tiles[tx, ty] = QImage(str(self.directory / f"{tx}_{ty}.png"))
        tile = self.tiles[tx, ty]
        if tile.isNull():
            return None
        color = tile.pixelColor(ix, iy)
        return color.red() * 256 + color.green() + color.blue() / 256 - 32768


def elevation_stats(samples, on_land, world, inverse, elevation):
    ground = [world((point.x(), point.y())) for point in samples if on_land(point)]
    heights = [elevation.at(inverse((point.real, point.imag))) for point in ground]
    values = sorted(height for height in heights if height is not None)
    if len(values) < 24 or len(values) < .9 * len(ground):
        return None
    index = len(values) - 1
    low, high = values[round(.05 * index)], values[round(.95 * index)]
    return {"land_samples": len(ground), "elevation_samples": len(values),
            "p05_m": round(low, 1), "p95_m": round(high, 1), "relief_m": round(high - low, 1)}


def checkpoint_errors(fit, checkpoints, forward):
    pc, gc, factor, _ = fit
    return {entry["name"]: round(abs(gc + (complex(entry["pixel"][0], -entry["pixel"][1]) - pc)
                                     * factor - complex(*forward(entry["lonlat"]))))
            for entry in checkpoints}


def score_terrain(properties):
    comparison = Counter()
    disagreements = []
    for props in properties:
        official = props["official_terrain"]
        if not official or props["official_surface"] == "Water":
            continue
        if official in (["Steppe"], ["Clear"]):
            expected = official[0]
            for label, field in (("Steppe baseline", "steppe_baseline"),
                                 ("Historical built-up proxy", "landcover_experiment")):
                candidate = props[field]
                comparison[f"{label} / {expected} / {'match' if candidate == expected else 'deferred' if candidate is None else 'miss'}"] += 1
                if label == "Historical built-up proxy" and candidate != expected:
                    disagreements.append({"hex": props["printed_hex"], "expected": expected, "suggestion": candidate})
        expected_relief = any(tag in ("Hills", "Mountain", "High Mountain", "Desert Hills") for tag in official)
        suggested_relief = props["hills_experiment"]
        scope = "relief present" if expected_relief else "relief absent"
        result = "deferred" if suggested_relief is None else "match" if expected_relief == suggested_relief else "miss"
        comparison[f"Elevation relief / {scope} / {result}"] += 1
    return dict(comparison), disagreements


def surface_class(fraction):
    """Ignore small clipping slivers at the pilot's source resolution."""
    if fraction <= .02:
        return "Water"
    if fraction >= .98:
        return "Land"
    return "Mixed land/water"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "AI/kerch-pilot.json")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--standalone", action="store_true",
                        help="Render generated cells without a campaign artwork or reference lookup.")
    args = parser.parse_args()
    if args.output is None:
        args.output = ROOT / ("AI/kerch-generated" if args.standalone else "AI/kerch-preview")
    config = json.loads(args.config.read_text(encoding="utf-8"))
    forward, inverse = local_projection(config["origin_lonlat"])
    fitted = fit_artwork(config["anchors"], forward)
    pc, gc, factor, residuals = fitted
    if not abs(factor):
        raise ValueError("Artwork anchors have zero fitted scale.")
    first = tuple(config["anchor_key"])
    region = region_for(first)
    official_grid = region["grid"]
    pitch = config["hex_spacing_m"]
    if pitch <= 0:
        raise ValueError("Hex spacing must be positive.")
    grid = {"sideways": official_grid["sideways"], "dx": pitch * sqrt(3) / 2,
            "dy": pitch, "x0": 0, "y0": 0}
    anchor_x, anchor_y = hex_center(grid, *first[2:])
    grid["x0"] = -anchor_y if grid["sideways"] else -anchor_x
    grid["y0"] = -anchor_x if grid["sideways"] else -anchor_y
    artwork_anchor = complex(*hex_center(official_grid, *first[2:])).conjugate()
    world_anchor = gc + (artwork_anchor - pc) * factor
    rotation = factor / abs(factor)

    def world(point):
        return world_anchor + complex(*point).conjugate() * rotation

    def pilot_plane(lonlat):
        point = ((complex(*forward(lonlat)) - world_anchor) / rotation).conjugate()
        return point.real, point.imag

    modern_land = geography(args.config.parent / config["modern_land"], pilot_plane)
    coverage = QPainterPath()
    if "modern_bounds_lonlat" in config:
        west, south, east, north = config["modern_bounds_lonlat"]
        corners = [(west, south), (east, south), (east, north), (west, north)]
        coverage = polygon_path([corners], pilot_plane)
    elif args.standalone:
        raise ValueError("Standalone generation requires the modern land data coverage bounds.")
    historical = QPainterPath()
    sheet_frames = QPainterPath()
    mapped_land = QPainterPath()
    if config.get("historical_land"):
        frames_file = args.config.parent / config["historical_coverage"]
        historical = geography(frames_file, pilot_plane)
        if args.standalone:
            sheet_frames = geography(frames_file, pilot_plane, merge=False)
        mapped_land = geography(args.config.parent / config["historical_land"], pilot_plane)

    def on_land(point):
        return (mapped_land if historical.contains(point) else modern_land).contains(point)

    built_up = QPainterPath()
    if config.get("historical_built_up"):
        built_up = geography(args.config.parent / config["historical_built_up"], pilot_plane)
    elevation = None
    if config.get("elevation"):
        source = config["elevation"]
        elevation = TerrariumElevation(args.config.parent / source["directory"], source["zoom"])

    artwork_dir = ROOT / "assets/maps"
    playable = set() if args.standalone else set(campaign_cells(artwork_dir))
    saved = {} if args.standalone else {
        tuple(row["key"]): row["properties"] for row in
        json.loads((ROOT / "map_terrain.json").read_bytes())["hexes"]
    }
    cells, features, transport_cells = [], [], []
    coordinates = [tuple(pair) for pair in config["cells"]]
    if not coordinates or len(set(coordinates)) != len(coordinates):
        raise ValueError("Cell coordinates must be nonempty and unique.")
    for column, row in coordinates:
        key = (*first[:2], column, row)
        if not args.standalone and key not in playable:
            raise ValueError(f"Pilot reference key is outside the campaign: {key}")
        x, y = hex_center(grid, column, row)
        ring = hex_vertices(grid, x, y)
        polygon = polygon_path([ring], lambda point: point)
        samples = list(interior_samples(polygon, 48))
        if args.standalone and any(not coverage.contains(QPointF(*point)) for point in ring):
            raise ValueError(f"Cell {(column, row)} extends outside the configured land data coverage.")
        fraction = sum(on_land(point) for point in samples) / len(samples)
        modern_fraction = covered_fraction(samples, modern_land)
        surface = surface_class(fraction)
        built_fraction = covered_fraction(samples, built_up)
        baseline = "Steppe" if surface != "Water" and config.get("ecoregion_steppe_baseline") else None
        landcover = baseline
        if baseline and built_fraction >= config["clear_built_up_fraction"]:
            landcover = "Clear"
        relief = (elevation_stats(list(interior_samples(polygon, 24)), on_land, world, inverse, elevation)
                  if elevation is not None and surface != "Water" else None)
        hills = relief["relief_m"] >= config["hills_relief_m"] if relief else None
        suggestion = ["Lake/Sea"] if surface == "Water" else [tag for tag in (landcover, "Hills" if hills else None) if tag]
        official = saved.get(key, {})
        known = terrain_component_verified(official)
        official_surface = official.get("surface") if known else None
        cell_id = f'{config.get("grid_id", "kerch-local")}:{column}:{row}'
        label = f"{column},{row}" if args.standalone else printed_hex_number(region, column, row)
        props = {"cell_id": cell_id, "grid_coordinates": [column, row],
                 "reference_key": None if args.standalone else key, "printed_hex": label, "surface_suggestion": surface,
                 "terrain_suggestion": suggestion, "steppe_baseline": baseline, "landcover_experiment": landcover,
                 "historical_built_up_fraction": round(built_fraction, 3), "elevation": relief, "hills_experiment": hills,
                 "land_fraction": round(fraction, 3), "touches_historical_coverage": polygon.intersects(historical),
                 "historical_coverage_fraction": round(covered_fraction(samples, historical), 3),
                 "modern_only_land_fraction": round(modern_fraction, 3),
                 "modern_only_surface": surface_class(modern_fraction),
                 "official_surface": official_surface, "official_terrain": official.get("terrain") if known else None}
        # Reverse the screen-space ring for GeoJSON's counterclockwise exterior.
        coords = [inverse((p.real, p.imag)) for p in map(world, reversed(ring))]
        features.append({"type": "Feature", "id": cell_id, "geometry": {"type": "Polygon",
                         "coordinates": [coords + [coords[0]]]}, "properties": props})
        cells.append((key, polygon, props))
        transport_cells.append((cell_id, ring, surface))

    args.output.mkdir(parents=True, exist_ok=True)
    output = {"type": "FeatureCollection", "features": features}
    (args.output / "hexes.geojson").write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    comparable = [p for _, _, p in cells if p["official_surface"] in ("Land", "Water", "Mixed land/water")]
    scores, disagreements = score_terrain(p for _, _, p in cells)
    measured = [p for p in comparable if p["elevation"] is not None]
    relief_sensitivity = {
        str(threshold): sum(p["elevation"]["relief_m"] >= threshold for p in measured)
        for threshold in config.get("relief_sensitivity_m", ())
    }
    baseline_fit = fit_artwork(config["anchors"][:config.get("baseline_anchor_count", len(config["anchors"]))], forward)
    summary = {"mode": "standalone" if args.standalone else "comparison",
               "projection": "Spherical local azimuthal equidistant", "origin_lonlat": config["origin_lonlat"],
               "hex_spacing_m": pitch, "fitted_artwork_spacing_m": round(abs(factor) * official_grid["dy"]),
               "anchor_residual_m": dict(zip((a["name"] for a in config["anchors"]), residuals)),
               "checkpoint_residual_m": checkpoint_errors(fitted, config.get("checkpoints", ()), forward),
               "baseline_checkpoint_residual_m": checkpoint_errors(baseline_fit, config.get("checkpoints", ()), forward),
               "terrain_experiment_scores": scores, "landcover_disagreements": disagreements,
               "relief_sensitivity_hills_calls_on_reference_hexes": relief_sensitivity,
               "elevation_tiles_used": sorted(f"{x}_{y}.png" for (x, y), tile in elevation.tiles.items()
                                             if not tile.isNull()) if elevation else [],
               "sources": config["sources"], "generated": len(cells), "comparable_surfaces": len(comparable),
               "matching_surfaces": sum(p["official_surface"] == p["surface_suggestion"] for p in comparable),
               "modern_only_matching_surfaces": sum(p["official_surface"] == p["modern_only_surface"] for p in comparable),
               "historical_coverage_hexes": sum(p["touches_historical_coverage"] for _, _, p in cells),
               "surface_mismatches": [p for p in comparable if p["official_surface"] != p["surface_suggestion"]]}
    report_name = "generation.json" if args.standalone else "comparison.json"
    (args.output / report_name).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    if args.standalone:
        render_generated_map(args.output / "generated-map.png", cells, modern_land,
                             historical, mapped_land, pitch, sheet_frames=sheet_frames)
        render_style_sheet(args.output / "terrain-style.png", grid, pitch)
        if config.get("transport_geojson"):
            routes = json.loads((args.config.parent / config["transport_geojson"]).read_bytes())
            plan, traces = transport_plan(transport_cells, routes["features"], pilot_plane)
            (args.output / "transport-candidates.json").write_text(
                json.dumps(plan, indent=2) + "\n", encoding="utf-8")
            render_generated_map(args.output / "transport-preview.png", cells, modern_land,
                                 historical, mapped_land, pitch, "Historical transport candidates",
                                 sheet_frames=sheet_frames, route_traces=traces)
    else:
        render_preview(args.output / "comparison.png", artwork_dir / barbarossa_grids[first[0]]["filename"],
                       official_grid, cells, modern_land, historical, mapped_land, built_up, pitch)
    print(json.dumps(summary, indent=2))


def render_preview(path, artwork, official_grid, cells, modern_land, historical, mapped_land, built_up, pitch):
    centers = [hex_center(official_grid, *key[2:]) for key, _, _ in cells]
    xs, ys = zip(*centers)
    left, top = int(min(xs)) - 78, int(min(ys)) - 80
    width, height = int(max(xs)) - left + 78, int(max(ys)) - top + 80
    QImageReader.setAllocationLimit(2048)
    reader = QImageReader(str(artwork))
    reader.setClipRect(QRect(left, top, width, height))
    crop = reader.read()
    if crop.isNull():
        raise OSError(reader.errorString())

    image = QImage(width * 2 + 16, height + 35, QImage.Format.Format_RGB32)
    image.fill(QColor("#15252d"))
    painter = QPainter(image)
    # Explicitly load a font on Windows when the offscreen Qt plugin has no
    # system font discovery. On other platforms use the Qt default.
    if system_root := os.environ.get("SystemRoot"):
        font_id = QFontDatabase.addApplicationFont(str(Path(system_root) / "Fonts/arial.ttf"))
        if font_id >= 0:
            painter.setFont(QFont(QFontDatabase.applicationFontFamilies(font_id)[0], 11))
    painter.setPen(QColor("white"))
    painter.drawText(10, 22, "Official artwork")
    painter.drawText(width + 26, 22, "Projected geography  |  dashed outline = 1941 source coverage")
    painter.drawImage(0, 35, crop)
    painter.save()
    painter.translate(0, 35)
    for center in centers:
        vertices = hex_vertices(official_grid, *center)
        polygon = QPolygonF([QPointF(x - left, y - top) for x, y in vertices])
        painter.setPen(QPen(QColor("#ffde87"), 2))
        painter.drawPolygon(polygon)
    painter.restore()
    painter.save()
    painter.setClipRect(width + 16, 35, width, height)
    painter.fillRect(width + 16, 35, width, height, QColor("#247a99"))
    painter.translate(width + 16 + (xs[0] - left), 35 + (ys[0] - top))
    painter.scale(official_grid["dy"] / pitch, official_grid["dy"] / pitch)
    first_bounds = cells[0][1].boundingRect()
    painter.translate(-first_bounds.center().x(), -first_bounds.center().y())
    painter.fillPath(modern_land, QColor("#d5cd9e"))
    if not historical.isEmpty():
        painter.save()
        painter.setClipPath(historical, Qt.ClipOperation.IntersectClip)
        painter.fillPath(historical, QColor("#247a99"))
        painter.fillPath(mapped_land, QColor("#d5cd9e"))
        painter.restore()
    painter.setPen(QPen(QColor("#6e4d23"), 280, Qt.PenStyle.DashLine))
    painter.drawPath(historical)
    painter.fillPath(built_up, QColor("#9b7659"))
    for _, polygon, props in cells:
        differs = props["official_surface"] and props["official_surface"] != props["surface_suggestion"]
        painter.setPen(QPen(QColor("#c74331" if differs else "#153746"), 350))
        painter.drawPath(polygon)
        center = polygon.boundingRect().center()
        painter.save()
        painter.translate(center)
        painter.scale(pitch / official_grid["dy"], pitch / official_grid["dy"])
        painter.setPen(QColor("#091e28"))
        painter.drawText(QRect(-61, -21, 122, 42), Qt.AlignmentFlag.AlignCenter,
                         f'{props["printed_hex"]}  {props["land_fraction"]:.0%}\n'
                         f'{", ".join(props["terrain_suggestion"])}')
        painter.restore()
    painter.restore()
    painter.end()
    if not image.save(str(path)):
        raise OSError(f"Failed to save {path}")


if __name__ == "__main__":
    from PySide6.QtGui import QGuiApplication
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QGuiApplication([])
    main()
