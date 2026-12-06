"""Read and rebuild bounded D2MBANK1 containers without changing native model IDs."""

import struct
import zlib

from package_course_models import MAGIC, MARKER


def read_bank(data, regions):
    if not 40 <= len(data) <= 0x8000000:
        raise ValueError("Invalid host bank file size")
    magic, version, count, size, checksum, crom_crc, bank_crc, vrom_crc, total = struct.unpack_from("<8s8I", data)
    body = memoryview(data)[40:]
    if (magic != MAGIC or version != 1 or not 1 <= count <= 4096 or size != len(body)
            or size < count * 24 or size % 4 or checksum != zlib.crc32(body) or total > 5000000):
        raise ValueError("Invalid host bank header or checksum")
    if (crom_crc != zlib.crc32(regions["crom"]) or bank_crc != zlib.crc32(regions["banked_crom"][:0x4000000])
            or vrom_crc != zlib.crc32(regions["vrom"])
            or regions["vrom"][MARKER:MARKER + 64] != struct.pack("<8s3I44x", MAGIC, checksum, count, crom_crc)):
        raise ValueError("Host model bank does not match ROM regions")
    entries, expected, rendered = [], count * 24, 0
    for index in range(count):
        address, offset, length, payload_crc, polygons, vertices = struct.unpack_from("<6I", body, index * 24)
        if (address != (MARKER + 64 + index * 76) // 4 or offset != expected or not 0 < length <= 0x800000
                or length % 4 or offset + length > len(body) or not 0 < polygons <= 100000):
            raise ValueError("Invalid host model entry bounds")
        payload = body[offset:offset + length]
        if payload_crc != zlib.crc32(payload):
            raise ValueError("Host model payload checksum mismatch")
        entries.append({"address": address, "payload": payload, "polygons": polygons, "renderer_vertices": vertices})
        expected += length
        rendered += vertices
    if expected != len(body) or rendered != total:
        raise ValueError("Host bank totals mismatch")
    return entries


def write_bank(entries, regions):
    count = len(entries)
    if not 1 <= count <= 4096:
        raise ValueError("Invalid host bank model count")
    if len(regions["crom"]) != 0x800000 or len(regions["banked_crom"]) < 0x4000000 or len(regions["vrom"]) != 0x4000000:
        raise ValueError("Invalid host bank ROM sizes")
    table, streams, total = bytearray(), bytearray(), 0
    for index, entry in enumerate(entries):
        payload = entry["payload"]
        if (entry["address"] != (MARKER + 64 + index * 76) // 4 or not 0 < len(payload) <= 0x800000
                or len(payload) % 4 or not 0 < entry["polygons"] <= 100000 or not 0 <= entry["renderer_vertices"] <= 1200000):
            raise ValueError("Invalid host bank model entry")
        table.extend(struct.pack("<6I", entry["address"], count * 24 + len(streams), len(payload),
                                 zlib.crc32(payload), entry["polygons"], entry["renderer_vertices"]))
        streams.extend(payload)
        total += entry["renderer_vertices"]
    body = table + streams
    if total > 5000000 or len(body) + 40 > 0x8000000:
        raise ValueError("Host bank exceeds runtime limits")
    checksum, crom_crc = zlib.crc32(body), zlib.crc32(regions["crom"])
    vrom = bytearray(regions["vrom"])
    vrom[MARKER:MARKER + 64] = struct.pack("<8s3I44x", MAGIC, checksum, count, crom_crc)
    header = struct.pack("<8s8I", MAGIC, 1, count, len(body), checksum, crom_crc,
                         zlib.crc32(regions["banked_crom"][:0x4000000]), zlib.crc32(vrom), total)
    return header + body, bytes(vrom)
