from __future__ import annotations

import argparse
import csv
import gzip
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent
RAW_DIR = BASE_DIR / "raw"
BOUNDARY_DIR = RAW_DIR / "boundaries"
TILE_DIR = RAW_DIR / "osm_map_tiles"

USER_AGENT = "FoodDecisionSystem-Group06/1.0 (student project)"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OSM_MAP_URL = "https://api.openstreetmap.org/api/0.6/map"

ALLOWED_AMENITIES = {"restaurant", "fast_food"}


@dataclass(frozen=True)
class DistrictConfig:
    slug: str
    name: str
    query: str
    expected_relation_id: int


DISTRICTS = (
    DistrictConfig(
        slug="district-1",
        name="Quận 1",
        query="Quận 1, Hồ Chí Minh, Việt Nam",
        expected_relation_id=2587287,
    ),
    DistrictConfig(
        slug="district-5",
        name="Quận 5",
        query="Quận 5, Hồ Chí Minh, Việt Nam",
        expected_relation_id=3820432,
    ),
)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def request_bytes(url: str, *, attempts: int = 3) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return response.read()
        except (urllib.error.URLError, TimeoutError) as error:
            last_error = error
            if attempt + 1 < attempts:
                time.sleep(2 ** attempt)
    assert last_error is not None
    raise last_error


def load_or_fetch_boundary(config: DistrictConfig, *, refresh: bool) -> dict[str, Any]:
    BOUNDARY_DIR.mkdir(parents=True, exist_ok=True)
    path = BOUNDARY_DIR / f"{config.slug}.json"
    if path.exists() and not refresh:
        return json.loads(path.read_text(encoding="utf-8"))

    parameters = urllib.parse.urlencode(
        {
            "q": config.query,
            "format": "jsonv2",
            "limit": 5,
            "polygon_geojson": 1,
        }
    )
    results = json.loads(request_bytes(f"{NOMINATIM_URL}?{parameters}"))
    selected = next(
        (
            item
            for item in results
            if item.get("osm_type") == "relation"
            and int(item.get("osm_id", -1)) == config.expected_relation_id
        ),
        None,
    )
    if selected is None:
        raise RuntimeError(
            f"Không tìm thấy boundary relation {config.expected_relation_id} cho {config.name}."
        )
    if selected.get("geojson", {}).get("type") != "Polygon":
        raise RuntimeError(f"Boundary {config.name} không phải Polygon như dự kiến.")

    document = {
        "collected_at": utc_now(),
        "query": config.query,
        "source": "Nominatim / OpenStreetMap contributors",
        "result": selected,
    }
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    time.sleep(1.1)
    return document


def bbox_from_boundary(document: dict[str, Any]) -> tuple[float, float, float, float]:
    south, north, west, east = map(float, document["result"]["boundingbox"])
    return west, south, east, north


def tile_name(district_slug: str, bbox: tuple[float, float, float, float]) -> str:
    west, south, east, north = bbox
    compact = "_".join(f"{value:.7f}".replace("-", "m").replace(".", "p") for value in bbox)
    return f"{district_slug}__{compact}.osm.gz"


def split_bbox(bbox: tuple[float, float, float, float]) -> list[tuple[float, float, float, float]]:
    west, south, east, north = bbox
    if (east - west) >= (north - south):
        middle = (west + east) / 2
        return [(west, south, middle, north), (middle, south, east, north)]
    middle = (south + north) / 2
    return [(west, south, east, middle), (west, middle, east, north)]


def download_bbox(
    district_slug: str,
    bbox: tuple[float, float, float, float],
    *,
    refresh: bool,
    depth: int = 0,
) -> list[Path]:
    TILE_DIR.mkdir(parents=True, exist_ok=True)
    path = TILE_DIR / tile_name(district_slug, bbox)
    if path.exists() and not refresh:
        return [path]

    query = urllib.parse.urlencode({"bbox": ",".join(f"{value:.7f}" for value in bbox)})
    try:
        payload = request_bytes(f"{OSM_MAP_URL}?{query}", attempts=2)
    except urllib.error.HTTPError as error:
        if error.code == 400 and depth < 6:
            paths: list[Path] = []
            for child in split_bbox(bbox):
                paths.extend(
                    download_bbox(
                        district_slug,
                        child,
                        refresh=refresh,
                        depth=depth + 1,
                    )
                )
                time.sleep(0.4)
            return paths
        raise

    if not payload.startswith(b"<?xml"):
        raise RuntimeError(f"OSM Map API trả dữ liệu không phải XML cho bbox={bbox!r}")
    with gzip.open(path, "wb", compresslevel=9) as stream:
        stream.write(payload)
    time.sleep(0.4)
    return [path]


def tags_for(element: ET.Element) -> dict[str, str]:
    return {
        tag.attrib["k"]: tag.attrib["v"]
        for tag in element.findall("tag")
        if "k" in tag.attrib and "v" in tag.attrib
    }


def point_in_polygon(lon: float, lat: float, coordinates: list[list[float]]) -> bool:
    inside = False
    previous = coordinates[-1]
    for current in coordinates:
        x1, y1 = previous
        x2, y2 = current
        crosses = (y1 > lat) != (y2 > lat)
        if crosses:
            intersection = (x2 - x1) * (lat - y1) / (y2 - y1) + x1
            if lon < intersection:
                inside = not inside
        previous = current
    return inside


def normalize_url(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    if value.startswith(("http://", "https://")):
        return value
    if value.startswith("www."):
        return f"https://{value}"
    if "." in value and " " not in value:
        return f"https://{value}"
    return value


def build_address(tags: dict[str, str]) -> str | None:
    if tags.get("addr:full"):
        return tags["addr:full"].strip()
    parts = [tags.get("addr:housenumber"), tags.get("addr:street")]
    address = " ".join(part.strip() for part in parts if part and part.strip())
    return address or None


def candidate_from_element(
    element: ET.Element,
    *,
    osm_type: str,
    lon: float,
    lat: float,
    district_name: str,
    polygon: list[list[float]],
) -> dict[str, Any] | None:
    tags = tags_for(element)
    if tags.get("amenity") not in ALLOWED_AMENITIES:
        return None
    name = tags.get("name") or tags.get("name:vi") or tags.get("brand")
    if not name or not point_in_polygon(lon, lat, polygon):
        return None
    if tags.get("disused") == "yes" or tags.get("access") == "private":
        return None

    osm_id = int(element.attrib["id"])
    official_url = normalize_url(
        tags.get("website")
        or tags.get("contact:website")
        or tags.get("facebook")
        or tags.get("contact:facebook")
    )
    phone = tags.get("phone") or tags.get("contact:phone")
    return {
        "osm_type": osm_type,
        "osm_id": osm_id,
        "external_id": f"{osm_type}/{osm_id}",
        "osm_url": f"https://www.openstreetmap.org/{osm_type}/{osm_id}",
        "name": name.strip(),
        "amenity": tags["amenity"],
        "district": district_name,
        "ward": tags.get("addr:ward") or tags.get("addr:suburb"),
        "address_line": build_address(tags),
        "latitude": round(lat, 7),
        "longitude": round(lon, 7),
        "cuisine": tags.get("cuisine"),
        "opening_hours": tags.get("opening_hours"),
        "phone": phone.strip() if phone else None,
        "official_url": official_url,
        "source_updated_at": element.attrib.get("timestamp"),
        "tags": tags,
    }


def extract_from_tile(
    path: Path,
    *,
    district_name: str,
    polygon: list[list[float]],
) -> list[dict[str, Any]]:
    with gzip.open(path, "rb") as stream:
        root = ET.parse(stream).getroot()

    nodes: dict[str, tuple[float, float]] = {}
    candidates: list[dict[str, Any]] = []
    for node in root.findall("node"):
        lon = float(node.attrib["lon"])
        lat = float(node.attrib["lat"])
        nodes[node.attrib["id"]] = (lon, lat)
        candidate = candidate_from_element(
            node,
            osm_type="node",
            lon=lon,
            lat=lat,
            district_name=district_name,
            polygon=polygon,
        )
        if candidate:
            candidates.append(candidate)

    for way in root.findall("way"):
        points = [nodes[nd.attrib["ref"]] for nd in way.findall("nd") if nd.attrib.get("ref") in nodes]
        if not points:
            continue
        lon = sum(point[0] for point in points) / len(points)
        lat = sum(point[1] for point in points) / len(points)
        candidate = candidate_from_element(
            way,
            osm_type="way",
            lon=lon,
            lat=lat,
            district_name=district_name,
            polygon=polygon,
        )
        if candidate:
            candidates.append(candidate)
    return candidates


def write_candidates(candidates: list[dict[str, Any]], metadata: dict[str, Any]) -> None:
    json_path = BASE_DIR / "q1_q5_osm_candidates_raw.json"
    json_path.write_text(
        json.dumps({"metadata": metadata, "candidates": candidates}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    columns = [
        "external_id",
        "name",
        "amenity",
        "district",
        "ward",
        "address_line",
        "latitude",
        "longitude",
        "cuisine",
        "opening_hours",
        "phone",
        "official_url",
        "osm_url",
        "source_updated_at",
    ]
    with (BASE_DIR / "q1_q5_osm_candidates.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(candidates)


def collect(*, refresh: bool) -> list[dict[str, Any]]:
    cached_output = BASE_DIR / "q1_q5_osm_candidates_raw.json"
    if cached_output.exists() and not refresh:
        cached_document = json.loads(cached_output.read_text(encoding="utf-8"))
        return cached_document["candidates"]

    all_candidates: dict[str, dict[str, Any]] = {}
    boundary_metadata: list[dict[str, Any]] = []
    tile_paths: list[str] = []

    for config in DISTRICTS:
        boundary = load_or_fetch_boundary(config, refresh=refresh)
        polygon = boundary["result"]["geojson"]["coordinates"][0]
        bbox = bbox_from_boundary(boundary)
        paths = download_bbox(config.slug, bbox, refresh=refresh)
        for path in paths:
            tile_paths.append(path.relative_to(BASE_DIR).as_posix())
            for candidate in extract_from_tile(
                path,
                district_name=config.name,
                polygon=polygon,
            ):
                all_candidates[candidate["external_id"]] = candidate
        boundary_metadata.append(
            {
                "district": config.name,
                "relation_id": config.expected_relation_id,
                "boundary_file": (BOUNDARY_DIR / f"{config.slug}.json").relative_to(BASE_DIR).as_posix(),
            }
        )

    candidates = sorted(
        all_candidates.values(),
        key=lambda item: (item["district"], item["name"].casefold(), item["external_id"]),
    )
    metadata = {
        "collected_at": utc_now(),
        "source": "OpenStreetMap contributors",
        "license": "ODbL 1.0",
        "attribution_url": "https://www.openstreetmap.org/copyright",
        "method": "OSM Map API + local historic-district polygon filter",
        "boundaries": boundary_metadata,
        "raw_tile_files": tile_paths,
        "candidate_count": len(candidates),
        "counts_by_district": {
            config.name: sum(item["district"] == config.name for item in candidates)
            for config in DISTRICTS
        },
    }
    write_candidates(candidates, metadata)
    return candidates


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Thu thập POI quán ăn OSM cho Quận 1 và Quận 5.")
    parser.add_argument("--refresh", action="store_true", help="Tải lại boundary và raw OSM cache.")
    args = parser.parse_args()
    candidates = collect(refresh=args.refresh)
    print(f"Collected {len(candidates)} candidates")
    for config in DISTRICTS:
        count = sum(item["district"] == config.name for item in candidates)
        print(f"{config.name}: {count}")


if __name__ == "__main__":
    main()

