"""Remove verified elevated Dome props, giant tire and animated flag cloth."""

import hashlib
import struct

from course_props import NODE_BLOCK, ROOT_COUNT, ROOT_TABLE
from course_scene import BANK_SHA256, VROM_SHA256, decode_model, inspect_scene
from package_course_models import PLACEHOLDER


TIRE_MODEL = 0xE0B717
TIRE_ROOT_INDEX = 361
TIRE_ROOT = 0xBE8DA
TIRE_REFERENCE_OFFSET = 0x504BB4
TIRE_MODEL_END = 0x382EDBC
TIRE_HEADER_SHA256 = "4eef28b15d4fee144d63ce2372565e5d0361fb2c076fb60e3217852ed33bb6ea"
FLAG_NODE_START = 0x4141D8
FLAG_FRAME_START = 0x318
FLAG_CLOTH_FRAMES = 60
FLAG_NODE_SHA256 = "c726fc8a6f69f6aa16efd06a2b2c1759c80c34377ba762db4b21624b2d290c7a"
FLAG_HEADERS_SHA256 = "adfd850113e43726b0ad6b96c23e733f6c2b2b075cdae2fb37085d651100bb30"


def hide_models(source, models):
    claimed = set()
    for model in models:
        start, end = model["start"], model["end"]
        if not 0 <= start <= end - len(PLACEHOLDER) <= len(source) - len(PLACEHOLDER) or start % 4:
            raise ValueError("Invalid verified model bounds")
        occupied = set(range(start, start + len(PLACEHOLDER)))
        if claimed.intersection(occupied):
            raise ValueError("Overlapping hidden model headers")
        claimed.update(occupied)
    output = bytearray(source)
    for model in models:
        output[model["start"]:model["start"] + len(PLACEHOLDER)] = PLACEHOLDER
    return bytes(output)


def verified_giant_tire(bank, vrom):
    root = struct.unpack_from("<I", bank, ROOT_TABLE + TIRE_ROOT_INDEX * 4)[0]
    if root != TIRE_ROOT:
        raise ValueError("Verified tire root changed")
    reference = struct.unpack_from("<I", bank, TIRE_REFERENCE_OFFSET)[0]
    if reference != (0x1000000 | TIRE_MODEL):
        raise ValueError("Verified tire model reference changed")
    start = TIRE_MODEL * 4
    if hashlib.sha256(vrom[start:start + len(PLACEHOLDER)]).hexdigest() != TIRE_HEADER_SHA256:
        raise ValueError("Verified tire model header changed")
    _, models = inspect_scene(bank, [root], NODE_BLOCK)
    if set(models) != {TIRE_MODEL} or models[TIRE_MODEL]["references"] != [{"offset": TIRE_REFERENCE_OFFSET, "reference": reference}]:
        raise ValueError("Verified tire root graph changed")
    polygons, end = decode_model(vrom, TIRE_MODEL, models[TIRE_MODEL]["world"])
    if len(polygons) != 72 or end != TIRE_MODEL_END:
        raise ValueError("Verified tire model bounds changed")
    return {"model": TIRE_MODEL, "root_index": TIRE_ROOT_INDEX, "root": root,
            "reference_offset": TIRE_REFERENCE_OFFSET, "vrom_start": start, "vrom_end": end,
            "header_sha256": TIRE_HEADER_SHA256,
            "native_object_crom_offset": 0x6BB39C,
            "evidence": {"frame": 5200,
                         "capture_package_sha256": "d2daec26dc57df7cb944874043370abf5326a920f45973d38d4b453e934bb1d4",
                         "capture_binary_sha256": "02843b269789b7b282a97dbc9cc87aaeebc4c4c9c057f6771ab6c3a3a1c0385b",
                         "scene_trace": "runtime/course-research/belem-tire-scene-5200-v1/custom/scene.csv",
                         "scene_trace_sha256": "3e0677a5f76574c7ef14bb85f12662b80a5f529810181682d8a0d46634717ab1",
                         "frame_capture": "runtime/course-research/belem-tire-scene-5200-v1/custom/frame_005200.png",
                         "frame_sha256": "3c27c155cad8d97badb41208ce6e665f382f586a2b61725ba3ad25788cdce931"}}


def verified_giant_flags(bank, vrom):
    nodes = bank[FLAG_NODE_START:FLAG_NODE_START + 63 * 40]
    if hashlib.sha256(nodes).hexdigest() != FLAG_NODE_SHA256:
        raise ValueError("Verified flag root graph changed")
    addresses = [0xB16FF0 + index * 0x23A for index in range(FLAG_CLOTH_FRAMES)]
    headers = b"".join(vrom[address * 4:address * 4 + len(PLACEHOLDER)] for address in addresses)
    if hashlib.sha256(headers).hexdigest() != FLAG_HEADERS_SHA256:
        raise ValueError("Verified flag model headers changed")
    models = []
    for index, address in enumerate(addresses):
        reference_offset = FLAG_NODE_START + index * 40 + 28
        if struct.unpack_from("<I", bank, reference_offset)[0] != (0x1000000 | address):
            raise ValueError("Verified flag model reference changed")
        polygons, end = decode_model(vrom, address, (0, 0, 0))
        start = address * 4
        if len(polygons) != 30 or end != start + 0x8E8:
            raise ValueError("Verified flag cloth geometry changed")
        heights = [vertex["position"][1] for polygon in polygons for vertex in polygon["vertices"]]
        models.append({"model": address, "frame_id": FLAG_FRAME_START + index,
                       "reference_offset": reference_offset, "start": start, "end": end,
                       "minimum_height": min(heights), "maximum_height": max(heights)})
    return {"frame_ids": list(range(FLAG_FRAME_START, FLAG_FRAME_START + FLAG_CLOTH_FRAMES)),
            "models": models, "preserved_tail_frame_ids": [0x354, 0x355, 0x356],
            "evidence": {"frame": 5050, "native_task_ram": 0x578A0,
                         "native_frame_table_crom_offset": 0x6C095E,
                         "crom_frame_table_sha256": "d9ca5cad851bedfd71d2042a0a4be6c239009781c56d8b3a39455b7853cc8e63",
                         "bank_node_start": FLAG_NODE_START, "bank_node_sha256": FLAG_NODE_SHA256,
                         "model_headers_sha256": FLAG_HEADERS_SHA256,
                         "ram_root_table": 0x7203F0, "ram_to_bank_offset": 0x2094E0,
                         "ram_snapshot_sha256": "f21cf3847b83d9e89312fc9bb29e8d6c89b0fd9447d48644665a6eda6867baa6",
                         "capture_package_sha256": "5c9547de9b93bea149f54c11ca0ec9430e4663f9f75c5862b8bc1659ae41b37b",
                         "capture_binary_sha256": "02843b269789b7b282a97dbc9cc87aaeebc4c4c9c057f6771ab6c3a3a1c0385b",
                         "scene_trace": "runtime/course-research/belem-arcade-city-race-v10/custom/scene.csv",
                         "scene_trace_sha256": "a1189a001c331ef7e20208d8fcdefda4d776404c42eaaf46a35197d3d6df5913",
                         "frame_capture": "runtime/course-research/belem-arcade-city-race-v10/custom/frame_005050.png",
                         "frame_sha256": "05d6e9241e07287060d903dd28c3bd6ca19f41f953bcfdf12dd78989b92dfe33"}}


def remove_dome(bank, vrom):
    if hashlib.sha256(bank).hexdigest() != BANK_SHA256 or hashlib.sha256(vrom).hexdigest() != VROM_SHA256:
        raise ValueError("Dome inventory requires verified original scene regions")
    tire = verified_giant_tire(bank, vrom)
    flags = verified_giant_flags(bank, vrom)
    roots = struct.unpack_from(f"<{ROOT_COUNT}I", bank, ROOT_TABLE)
    inventory = {}
    for index, root in enumerate(roots):
        _, models = inspect_scene(bank, [root], NODE_BLOCK)
        for address, instance in models.items():
            polygons, end = decode_model(vrom, address, instance["world"])
            heights = [vertex["position"][1] for polygon in polygons for vertex in polygon["vertices"]]
            record = inventory.setdefault(address, {"start": address * 4, "end": end, "roots": [],
                                                     "minimum_height": min(heights), "maximum_height": max(heights)})
            record["roots"].append(index)
            record["minimum_height"] = min(record["minimum_height"], min(heights))
            record["maximum_height"] = max(record["maximum_height"], max(heights))
    selected = [record for record in inventory.values() if record["minimum_height"] >= 100]
    sky = inventory[0xE17BAA]
    if hashlib.sha256(vrom[sky["start"]:sky["start"] + 76]).hexdigest() != "623fcc059761fad49eeb766f85ef506fd911f49c963605205ca279c505e21c58":
        raise ValueError("Original Dome sky shell differs from the verified model")
    if sky not in selected:
        selected.append(sky)
    tire_model = inventory[TIRE_MODEL]
    if (tire_model["roots"] != [TIRE_ROOT_INDEX] or tire_model["start"] != tire["vrom_start"]
            or tire_model["end"] != tire["vrom_end"] or tire_model in selected):
        raise ValueError("Verified tire model inventory changed")
    selected.append(tire_model)
    selected.extend(flags["models"])
    if not selected:
        raise ValueError("Verified Dome inventory unexpectedly empty")
    output = hide_models(vrom, selected)
    return output, {"scope": "Elevated Dome props, verified sky shell, giant tire and flag cloth frames",
                    "preserved": "Other lower models, three small flag-tail meshes, gameplay code, native collision and object scheduling",
                    "models": selected, "giant_tire": tire, "giant_flags": flags,
                    "removed_models": len(selected), "changed_header_bytes": len(selected) * len(PLACEHOLDER)}
