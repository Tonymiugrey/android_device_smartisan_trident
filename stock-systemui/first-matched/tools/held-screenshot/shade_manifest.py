"""Insert the existing crop route's private shade-state provider without relinking resources."""

import struct

NAME = "com.android.systemui.screenshot.r1port.SosShadeState"
AUTH = "com.android.systemui.r1sos.shadestate"
PROCESS = "com.android.systemui"
XMLNS = "http://schemas.android.com/apk/res/android"
NO_INDEX = 0xffffffff


def uint32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def pool_string(pool, offset):
    length = struct.unpack_from("<H", pool, offset)[0]
    end = offset + 2 + 2 * length
    assert length < 0x8000 and pool[end:end + 2] == b"\0\0"
    return pool[offset + 2:end].decode("utf-16-le")


def encode_string(value):
    return struct.pack("<H", len(value)) + value.encode("utf-16-le") + b"\0\0"


def provider_node(names, resources):
    namespace = names.index(XMLNS)
    tag = names.index("provider")

    def attribute(name, resource, value):
        matches = [index for index, field in enumerate(names[:len(resources)])
                   if field == name and resources[index] == resource]
        assert len(matches) == 1, (name, matches)
        # Android's XML stores boolean false as TYPE_INT_BOOLEAN with no raw string.
        raw, typed, data = (NO_INDEX, 0x12000008, 0) if value is False else (
            value, 0x03000008, value)
        return struct.pack("<5I", namespace, matches[0], raw, typed, data)

    attributes = [
        ("name", 0x01010003, len(names)),
        ("exported", 0x01010010, False),
        ("process", 0x01010011, names.index(PROCESS)),
        ("authorities", 0x01010018, len(names) + 1),
        ("grantUriPermissions", 0x0101001b, False),
        ("directBootAware", 0x01010505, False),
    ]
    encoded = b"".join(attribute(*item) for item in attributes)
    start = struct.pack("<HH5I6H", 0x102, 16, 36 + len(encoded), 0, NO_INDEX, NO_INDEX,
                        tag, 20, 20, len(attributes), 0, 0, 0)
    end = struct.pack("<HH5I", 0x103, 16, 24, 0, NO_INDEX, NO_INDEX, tag)
    return start + encoded + end


def application_end(data, offset, names):
    target = None
    ancestors = []
    while offset < len(data):
        kind, _, size = struct.unpack_from("<HHI", data, offset)
        if kind == 0x102:
            ancestors.append(names[uint32(data, offset + 20)])
        if kind == 0x103:
            name = names[uint32(data, offset + 20)]
            assert ancestors.pop() == name
            if name == "application":
                assert target is None
                target = offset
        offset += size
    assert target is not None and not ancestors and offset == len(data)
    return target


def add_shade_provider(data):
    assert struct.unpack_from("<HHI", data) == (3, 8, len(data))
    kind, header, size, count, styles, flags, start, style_start = struct.unpack_from(
        "<HH6I", data, 8)
    # This pinned manifest has a UTF-16 string pool and no styles.
    assert (kind, header, styles, flags, start, style_start) == (1, 28, 0, 0, 28 + 4 * count, 0)
    pool = data[8 + start:8 + size]
    names = [pool_string(pool, uint32(data, 36 + 4 * i)) for i in range(count)]
    assert NAME not in names and AUTH not in names and PROCESS in names
    resources_offset = 8 + size
    kind, header, res_size = struct.unpack_from("<HHI", data, resources_offset)
    assert (kind, header) == (0x180, 8)
    resources = struct.unpack_from(f"<{(res_size - 8) // 4}I", data, resources_offset + 8)
    target = application_end(data, resources_offset + res_size, names)
    child = provider_node(names, resources)

    new_name = encode_string(NAME)
    new_strings = new_name + encode_string(AUTH)
    new_strings += bytes(-len(new_strings) % 4)
    # Preserve the old pool bytes, indexes and padding while appending two strings.
    new_pool_header = struct.pack("<HH6I", 1, 28, size + 8 + len(new_strings),
                                  count + 2, 0, flags, start + 8, 0)
    new_offsets = struct.pack("<II", len(pool), len(pool) + len(new_name))
    body = (new_pool_header + data[36:8 + start] + new_offsets + pool + new_strings
            + data[resources_offset:target] + child + data[target:])
    return struct.pack("<HHI", 3, 8, 8 + len(body)) + body
