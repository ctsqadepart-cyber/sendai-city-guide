"""將仙台的 OpenStreetMap 快照轉成網站使用的壓縮向量結構。"""
import argparse
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

BOUNDS = (140.40, 38.09, 141.17, 38.49)
ORIGIN = (140.87, 38.26)
CITY_SCALE = 87_315
LAT_SCALE = 111_195
WIDTH = {
    "motorway": 16, "trunk": 13, "primary": 10, "secondary": 8, "tertiary": 7,
    "residential": 5, "unclassified": 5, "living_street": 4, "service": 3,
    "pedestrian": 3.4, "footway": 2, "cycleway": 2, "track": 2.5, "path": 1.6,
}
MAJOR = {"motorway", "trunk", "primary", "secondary"}
PARKS = {"park", "garden", "nature_reserve", "golf_course"}
ASSET_LIMIT = 18_000
DETAIL_CENTERS = (
    (140.856,38.253), (140.865,38.250), (140.869,38.265), (140.840,38.273),
    (140.895,38.261), (140.902,38.256), (140.989,38.273), (140.901,38.248),
    (140.953,38.240), (141.001,38.232), (140.844,38.244), (140.722,38.225),
    (140.603,38.275), (140.880,38.322), (140.883,38.320), (140.718,38.408),
)


def source_json(path):
    """讀取經確認成功的 Overpass 快照，不接受逾時回應。"""
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if data.get("remark") or not data.get("elements"):
        raise ValueError(f"圖資不完整：{path}")
    return data


def osm_points(geometry):
    """將 Overpass 經緯度統一為網站使用的順序與精度。"""
    return [tuple(round(point[key], 6) for key in ("lon", "lat")) for point in geometry]


def xml_ways(path):
    """逐一讀取 OSM 介面傳回的區域節點和街廓。"""
    nodes = {}
    for _, element in ET.iterparse(path, events=("end",)):
        if element.tag == "node":
            node_id = int(element.attrib["id"])
            nodes[node_id] = tuple(round(float(element.attrib[key]), 6) for key in ("lon", "lat"))
        elif element.tag == "way":
            points = [nodes.get(int(nd.attrib["ref"])) for nd in element.findall("nd")]
            tags = {tag.attrib["k"]: tag.attrib["v"] for tag in element.findall("tag")}
            if len(points) > 1 and None not in points and tags:
                yield int(element.attrib["id"]), tags, points
        if element.tag in ("node", "way", "relation"):
            element.clear()


def extent(points):
    """計算圖形方框，適用於裁切範圍及剔除太短的線。"""
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def in_view(points):
    """判斷輪廓方框是否碰到仙台導覽範圍。"""
    west, south, east, north = extent(points)
    return east >= BOUNDS[0] and north >= BOUNDS[1] and west <= BOUNDS[2] and south <= BOUNDS[3]


def is_ring(points):
    """只有至少三個不同頂點的封閉線可作多邊形。"""
    return len(points) >= 4 and points[0] == points[-1] and len(set(points[:-1])) >= 3


def polygon_area(points):
    """以本地平面近似輪廓面積，優先保留重要的大面。"""
    x0, y0 = points[0]
    return abs(sum(
        (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        for (x1, y1), (x2, y2) in zip(points, points[1:])
    )) * CITY_SCALE * LAT_SCALE * .5


def length(points):
    """依實際線段估算長度，供道路的顯示分級使用。"""
    return sum(math.hypot((x2-x1)*CITY_SCALE, (y2-y1)*LAT_SCALE)
               for (x1,y1),(x2,y2) in zip(points,points[1:]))


def simplify(points, tolerance):
    """保留輪廓特徵點，減少遠景裝置的載入與繪製負荷。"""
    if len(points) < 6:
        return points
    local = [(x * CITY_SCALE,y * LAT_SCALE) for x,y in points]
    stack = [(0,len(points)-1)]
    keep = {0,len(points)-1}
    threshold = tolerance * tolerance
    while stack:
        left,right = stack.pop()
        x1,y1 = local[left]
        x2,y2 = local[right]
        dx,dy = x2-x1,y2-y1
        squared = dx*dx + dy*dy
        largest = threshold
        split = None
        for i in range(left+1,right):
            x,y = local[i]
            ratio = min(1,max(0,((x-x1)*dx+(y-y1)*dy)/squared)) if squared else 0
            distance = (x-x1-ratio*dx)**2 + (y-y1-ratio*dy)**2
            if distance > largest:
                largest,split = distance,i
        if split is not None:
            keep.add(split)
            stack.extend(((left,split),(split,right)))
    result = [points[i] for i in sorted(keep)]
    return points if points[0]==points[-1] and not is_ring(result) else result


def joins(lines):
    """依共同端點組合分段的面環或海岸，支援反向的 OSM 成員。"""
    pending = list(lines)
    chains = []
    while pending:
        chain = pending.pop()
        while chain[0] != chain[-1]:
            for index, segment in enumerate(pending):
                if chain[-1] == segment[0]:
                    chain = chain + segment[1:]
                elif chain[-1] == segment[-1]:
                    chain = chain + segment[-2::-1]
                elif chain[0] == segment[-1]:
                    chain = segment[:-1] + chain
                elif chain[0] == segment[0]:
                    chain = segment[:0:-1] + chain
                else:
                    continue
                pending.pop(index)
                break
            else:
                break
        chains.append(chain)
    return chains


def inside(point, ring):
    """依射線相交數判斷島嶼或其他內環屬於哪個外環。"""
    x,y = point
    matched = False
    for (x1,y1),(x2,y2) in zip(ring,ring[1:]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            matched = not matched
    return matched


def extract_surfaces(source, layers):
    """保留實際的水域、河道和公園輪廓，支援多環面。"""
    appended_relations = set()
    for item in source["elements"]:
        if item["type"] != "relation":
            continue
        source_tags = item.get("tags", {})
        members = [(member["ref"],member["role"],osm_points(member["geometry"]))
                   for member in item.get("members",[]) if member.get("geometry")]
        outer = [ring for ring in joins([points for _,role,points in members if role=="outer"]) if is_ring(ring) and in_view(ring)]
        holes = [ring for ring in joins([points for _,role,points in members if role=="inner"]) if is_ring(ring)]
        for ring in outer:
            water = source_tags.get("natural")=="water"
            if polygon_area(ring) < (400 if water else 1800):
                continue
            precision = 4.5 if water or source_tags.get("name") else 9
            area = {"outer":simplify(ring,precision),
                    "holes":[simplify(hole,precision) for hole in holes if inside(hole[0],ring)]}
            if water:
                layers["waterAreas"].append(area)
            else:
                layers["parks"].append(area["outer"])
            appended_relations.update(ref for ref,_,_ in members)
    for item in source["elements"]:
        if item["type"] != "way" or not item.get("geometry") or item["id"] in appended_relations:
            continue
        tags = item.get("tags", {})
        points = osm_points(item["geometry"])
        if not is_ring(points) or not in_view(points):
            continue
        is_water = tags.get("natural")=="water"
        threshold = 300 if is_water else 1300
        if not tags.get("name"):
            threshold = 2_400 if is_water else 17_000
        if polygon_area(points) >= threshold:
            precision = 4.5 if tags.get("name") or is_water else 10
            layers["water" if is_water else "parks"].append(simplify(points,precision))


def building_height(tags):
    """以 OSM 建高或樓層擠出立體量體，部分建物以類型估算。"""
    fixed = re.fullmatch(r"(\d+(?:\.\d+)?)(?:\s*m)?",tags.get("height",""))
    floors = re.fullmatch(r"(\d+(?:\.\d+)?)",tags.get("building:levels",""))
    if fixed:
        return round(min(190,max(2.5,float(fixed[1]))),1)
    if floors:
        return round(min(190,max(2.5,float(floors[1])*3.2)),1)
    return {"industrial":9,"warehouse":9,"apartments":13,"commercial":10,"retail":8,
            "shed":3,"garage":3}.get(tags.get("building"),6.5)


def convert(source_dir, date):
    """彙整各種向量圖層，另行儲存延後載入的建物。"""
    broad = source_json(source_dir/"overview.json")
    surface = source_json(source_dir/"surface.json")
    road_source = source_json(source_dir/"local-roads.json")
    layers = {
        "origin": ORIGIN, "bounds": BOUNDS, "snapshot": date,
        "osmBase": broad.get("osm3s",{}).get("timestamp_osm_base"),
        "source": "https://wiki.openstreetmap.org/wiki/Overpass_API",
        "attribution": "© OpenStreetMap contributors", "license":"ODbL-1.0",
        "land":[], "islands":[], "water":[], "waterAreas":[], "parks":[],
        "roads":[], "overviewRoads":[], "rails":[], "waterways":[],
    }
    coast = []
    road_ids = set()
    for item in broad["elements"] + road_source["elements"]:
        tags = item.get("tags",{})
        if not item.get("geometry"):
            continue
        points = osm_points(item["geometry"])
        if tags.get("natural")=="coastline":
            if is_ring(points):
                if in_view(points) and polygon_area(points) > 900:
                    layers["islands"].append(simplify(points,3.7))
            else:
                coast.append(points)
            continue
        if not in_view(points) or tags.get("tunnel") not in (None,"no"):
            continue
        highway = tags.get("highway")
        bridge = tags.get("bridge") not in (None,"no")
        if highway in WIDTH and tags.get("area") != "yes":
            if highway in MAJOR:
                layers["overviewRoads"].append([WIDTH[highway],bridge,simplify(points,8)])
            if highway not in ("unclassified","cycleway") or tags.get("name") or length(points) > 220:
                layers["roads"].append([WIDTH[highway],bridge,simplify(points,4.9)])
                road_ids.add(item["id"])
        elif tags.get("railway") in ("rail","tram") and not tags.get("service"):
            layers["rails"].append([4.5 if tags["railway"]=="rail" else 2.4,bridge,simplify(points,4.5)])
        elif tags.get("waterway") in ("river","canal"):
            layers["waterways"].append([6 if tags["waterway"]=="river" else 4,False,simplify(points,8)])
    connected = joins(coast)
    for ring in connected:
        if is_ring(ring) and in_view(ring) and polygon_area(ring) > 900:
            layers["islands"].append(simplify(ring,3.7))
    mainland = max((line for line in connected if not is_ring(line)),
                   key=lambda points: extent(points)[3]-extent(points)[1])
    if mainland[0][1]>mainland[-1][1]:
        mainland.reverse()
    north_tip = mainland[-1]
    if len(mainland)<100 or mainland[0][1]>BOUNDS[1] or (north_tip[1]<BOUNDS[3] and north_tip[0]<BOUNDS[2]):
        raise ValueError("仙台灣海岸未完整串接。")
    # 從海岸離開框線的一側延伸，在可視範圍外沿山區邊界閉合。
    north_edge = max(BOUNDS[3]+.08,north_tip[1])
    layers["land"] = [*simplify(mainland,4.8),(north_tip[0],north_edge),
                      (140.26,north_edge),(140.26,mainland[0][1]),mainland[0]]
    if not inside(ORIGIN,layers["land"]) or inside((141.13,38.24),layers["land"]):
        raise ValueError("仙台平原或仙台灣的陸海方向不符。")
    extract_surfaces(surface,layers)

    structures = {}
    for path in sorted(source_dir.glob("*.osm")):
        for way_id,tags,points in xml_ways(path):
            building = tags.get("building")
            if building and building not in ("no","roof","construction") and way_id not in structures:
                if not is_ring(points) or not in_view(points):
                    continue
                area = polygon_area(points)
                x,y = points[0]
                downtown = 140.845 <= x <= 140.904 and 38.246 <= y <= 38.290
                important = bool(tags.get("name") or tags.get("height") or tags.get("building:levels"))
                if area >= (18 if important else (32 if downtown else 57)):
                    priority = (2.5 if downtown else 1.0) * area * (3 if important else 1)
                    structures[way_id] = (priority,[building_height(tags),building,simplify(points,.6)])
                continue
            if way_id in road_ids:
                continue
            highway = tags.get("highway")
            if highway in WIDTH and tags.get("tunnel") not in ("yes","culvert") and tags.get("area") != "yes":
                x,y = points[len(points)//2]
                close = any(((x-a)*CITY_SCALE)**2 + ((y-b)*LAT_SCALE)**2 < 670**2 for a,b in DETAIL_CENTERS)
                small_road = highway in ("footway","path","track","service","cycleway")
                minimum = 65 if close else (330 if small_road else 145)
                if highway not in MAJOR and not tags.get("name") and length(points) < minimum:
                    continue
                road_ids.add(way_id)
                layers["roads"].append([WIDTH[highway],tags.get("bridge") not in (None,"no"),
                                        simplify(points,1.75 if close else 4.6)])
            elif tags.get("man_made")=="bridge" and is_ring(points):
                road_ids.add(way_id)
                layers["roads"].append([0,True,simplify(points,1.25)])
    ranked = sorted(structures.values(),key=lambda item:item[0],reverse=True)[:ASSET_LIMIT]
    if len(layers["overviewRoads"])<300 or len(layers["waterAreas"])<15 or len(ranked)<200:
        raise ValueError("圖層缺少仙台道路、水域或建築。")
    return layers,[entry for _,entry in ranked]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir",required=True,type=Path,help="含 JSON 與區域 XML 的目錄")
    parser.add_argument("--date",required=True,help="實際圖資擷取日期")
    parser.add_argument("--output-dir",type=Path,default=Path("data"))
    args = parser.parse_args()
    layers,structures = convert(args.source_dir,args.date)
    args.output_dir.mkdir(parents=True,exist_ok=True)
    for filename,contents in (("map.json",layers),("structures.json",structures)):
        path = args.output_dir/filename
        path.write_text(json.dumps(contents,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
        print(f"{filename} {path.stat().st_size:,} B")
    print({key:len(layers[key]) for key in ("land","parks","water","waterAreas","roads","overviewRoads","rails","waterways")})
    print(f"{len(structures):,} 建築")
