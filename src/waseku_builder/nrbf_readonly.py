"""Bounded read-only MS-NRBF parser for the Data Center save subset.

Never invokes .NET BinaryFormatter.Deserialize, instantiates game objects,
executes native code or writes game saves. Only records observed in local
game-created examples are supported; not a general MS-NRBF implementation.
Format follows Microsoft's MS-NRBF Open Specification.
"""
from pathlib import Path
import math
import struct

MAX_SAVE_BYTES = 32 * 1024 * 1024
MAX_STRING_BYTES = 2 * 1024 * 1024


class ParseError(ValueError):
    pass


class Reader:
    def __init__(self, data):
        self.data = data
        self.p = 0

    def read(self, n):
        if n < 0 or n > 100_000_000 or self.p + n > len(self.data):
            raise ParseError(f"EOF/bad read n={n}, at 0x{self.p:x}")
        value = self.data[self.p:self.p + n]
        self.p += n
        return value

    def fmt(self, fmt):
        return struct.unpack("<" + fmt, self.read(struct.calcsize(fmt)))[0]

    def u8(self):
        return self.fmt("B")

    def i32(self):
        return self.fmt("i")

    def string(self):
        length = 0
        for i in range(5):
            byte = self.u8()
            length |= (byte & 127) << (7 * i)
            if not (byte & 128):
                break
        else:
            raise ParseError("Invalid string length")
        if length > MAX_STRING_BYTES:
            raise ParseError("String too large")
        return self.read(length).decode("utf-8", "replace")


PRIM = {1: "?", 2: "B", 5: None, 6: "d", 7: "h", 8: "i",
        9: "q", 10: "b", 11: "f", 12: "q", 13: "q", 14: "H",
        15: "I", 16: "Q"}


class Parser:
    def __init__(self, source):
        self.path = Path(source)
        if self.path.stat().st_size > MAX_SAVE_BYTES:
            raise ParseError("Save exceeds 32 MiB read-only parser limit")
        self.data = self.path.read_bytes()
        self.r = Reader(self.data)
        self.objs = {}
        self.types = {}
        self.libraries = {}
        self.records = []
        self.header = {}
        self.limits = {"objects": 100000, "array_items": 1000000, "members": 10000}

    def primitive(self, pt):
        if pt in (3, 18):
            return self.r.string()
        if pt == 5:
            return {"$decimal_raw": self.r.read(16).hex()}
        if pt not in PRIM:
            raise ParseError(f"Unknown primitive type {pt} at {self.r.p}")
        return self.r.fmt(PRIM[pt])

    def typeinfos(self, n):
        kinds = [self.r.u8() for _ in range(n)]
        result = []
        for bt in kinds:
            if bt in (0, 7):
                meta = self.r.u8()
            elif bt == 3:
                meta = self.r.string()
            elif bt == 4:
                meta = (self.r.string(), self.r.i32())
            elif bt in (1, 2, 5, 6):
                meta = None
            else:
                raise ParseError(f"Unknown binary member type {bt}")
            result.append((bt, meta))
        return result

    def read_array_items(self, total):
        if total < 0 or total > self.limits["array_items"]:
            raise ParseError("Invalid array count")
        values = []
        while len(values) < total:
            value = self.record(self.r.u8())
            if isinstance(value, tuple) and value and value[0] == "nullrun":
                if value[1] < 0 or value[1] > total - len(values):
                    raise ParseError("Too many nulls")
                values.extend([None] * value[1])
            else:
                values.append(value)
        return values

    def _reg(self, obj):
        if len(self.objs) >= self.limits["objects"]:
            raise ParseError("Too many objects")
        if obj["$id"] in self.objs:
            raise ParseError("Duplicate object ID")
        self.objs[obj["$id"]] = obj
        return obj

    def read_class(self, record_type):
        oid = self.r.i32()
        name = self.r.string()
        n = self.r.i32()
        if n < 0 or n > self.limits["members"]:
            raise ParseError("Invalid class member count")
        names = [self.r.string() for _ in range(n)]
        infos = self.typeinfos(n) if record_type in (4, 5) else [(2, None)] * n
        lib_id = self.r.i32() if record_type in (3, 5) else None
        template = (name, names, infos, lib_id)
        self.types[oid] = template
        return self._classvalues(oid, template)

    def _classvalues(self, oid, template):
        name, names, infos, lib_id = template
        obj = self._reg({"$id": oid, "$type": name, "$library": lib_id, "fields": {}})
        for key, (bt, pt) in zip(names, infos):
            obj["fields"][key] = self.primitive(pt) if bt == 0 else self.record(self.r.u8())
        return {"$ref": oid}

    def record(self, rt):
        if rt in (2, 3, 4, 5):
            return self.read_class(rt)
        if rt == 1:
            oid = self.r.i32()
            template_id = self.r.i32()
            if template_id not in self.types:
                raise ParseError("Missing class template")
            return self._classvalues(oid, self.types[template_id])
        if rt == 6:
            oid = self.r.i32()
            value = self.r.string()
            self._reg({"$id": oid, "$type": "System.String", "value": value})
            return {"$ref": oid}
        if rt == 9:
            return {"$ref": self.r.i32()}
        if rt == 10:
            return None
        if rt in (13, 14):
            return ("nullrun", self.r.u8() if rt == 13 else self.r.i32())
        if rt == 8:
            return self.primitive(self.r.u8())
        if rt in (15, 16, 17):
            oid = self.r.i32()
            n = self.r.i32()
            if n < 0 or n > self.limits["array_items"]:
                raise ParseError("Invalid array length")
            typ = {15: "primitive[]", 16: "object[]", 17: "string[]"}[rt]
            obj = self._reg({"$id": oid, "$type": typ, "items": []})
            if rt == 15:
                pt = self.r.u8()
                obj["$elementtype"] = pt
                obj["items"] = [self.primitive(pt) for _ in range(n)]
            else:
                obj["items"] = self.read_array_items(n)
            return {"$ref": oid}
        if rt == 7:
            oid = self.r.i32()
            mode = self.r.u8()
            rank = self.r.i32()
            if rank < 1 or rank > 20:
                raise ParseError("Invalid array rank")
            lengths = [self.r.i32() for _ in range(rank)]
            lower = [self.r.i32() for _ in range(rank)] if mode >= 3 else None
            bt = self.r.u8()
            extra = None
            if bt in (0, 7):
                extra = self.r.u8()
            elif bt == 3:
                extra = self.r.string()
            elif bt == 4:
                extra = (self.r.string(), self.r.i32())
            elif bt not in (1, 2, 5, 6):
                raise ParseError("Invalid array binary type")
            if any(length < 0 for length in lengths):
                raise ParseError("Negative array dimension")
            n = math.prod(lengths)
            if n > self.limits["array_items"]:
                raise ParseError("Array too large")
            obj = self._reg({"$id": oid, "$type": "BinaryArray",
                             "kind": mode, "lengths": lengths,
                             "lowerBounds": lower, "itemBinaryType": bt,
                             "extra": extra, "items": []})
            obj["items"] = (
                [self.primitive(extra) for _ in range(n)]
                if bt == 0 else self.read_array_items(n)
            )
            return {"$ref": oid}
        if rt == 12:
            lib_id = self.r.i32()
            self.libraries[lib_id] = self.r.string()
            return {"$library": lib_id}
        raise ParseError(f"Unrecognized record type {rt} at 0x{self.r.p - 1:x}")

    def parse(self):
        if self.r.u8() != 0:
            raise ParseError("Missing stream header")
        r = self.r
        self.header = {
            "rootId": r.i32(), "headerId": r.i32(),
            "major": r.i32(), "minor": r.i32(),
        }
        if (self.header["major"], self.header["minor"]) != (1, 0):
            raise ParseError("Unexpected NRBF stream version")
        while r.p < len(self.data):
            offset = r.p
            rt = r.u8()
            if rt == 11:
                break
            self.records.append((offset, rt, self.record(rt)))
        else:
            raise ParseError("Missing NRBF end marker")
        if r.p != len(self.data):
            raise ParseError("Trailing bytes after NRBF end marker")
        return self

    def resolve(self, ref, depth=0, seen=None):
        if seen is None:
            seen = set()
        if depth > 40:
            return {"$truncated_depth": True}
        if isinstance(ref, dict) and set(ref) == {"$ref"}:
            oid = ref["$ref"]
            if oid in seen:
                return {"$backref": oid}
            if oid not in self.objs:
                return {"$danglingref": oid}
            obj = self.objs[oid]
            typ = obj["$type"]
            if typ == "System.String":
                return obj["value"]
            if typ in ("primitive[]", "object[]", "string[]", "BinaryArray"):
                return [self.resolve(x, depth + 1, seen | {oid}) for x in obj["items"]]
            return {"__type": typ, "__id": oid, **{
                key: self.resolve(value, depth + 1, seen | {oid})
                for key, value in obj["fields"].items()
            }}
        if isinstance(ref, list):
            return [self.resolve(x, depth + 1, seen) for x in ref]
        if isinstance(ref, dict):
            return {key: self.resolve(value, depth + 1, seen) for key, value in ref.items()}
        return ref
