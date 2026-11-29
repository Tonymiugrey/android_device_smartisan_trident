"""Keep the R2 checked-row drawables in the shared R2 resource package."""

import argparse
from functools import partial
from hashlib import file_digest
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "stock-systemui/first-matched"))
from extract_r2_folder_framework import RESOURCES_SHA256
from port_r2_gallery import AAPT, R2_PLATFORM_RESOURCES_SHA256, attribute, prepare_manifest


def add_stock_drawables(resources, platform):
    from frameworks.base.tools.aapt2.Resources_pb2 import Reference, ResourceTable, XmlNode

    table = ResourceTable.FromString(resources.read("resources.pb"))
    shared, = [package for package in table.package if package.package_id.id == 2]
    drawables, = [kind for kind in shared.type if kind.name == "drawable"]
    stock_table = ResourceTable.FromString(platform.read("resources.pb"))
    stock, = [package for package in stock_table.package if package.package_id.id == 1]
    stock_drawables, = [kind for kind in stock.type if kind.name == "drawable"]
    stock_entries = {entry.entry_id.id: entry for entry in stock_drawables.entry}
    entry_id = max(entry.entry_id.id for entry in drawables.entry)
    files = {}
    selector_path = "res/drawable/selector_radio_choice.xml"
    selector = XmlNode.FromString(resources.read(selector_path))
    expected = {
        0x0108027F: "btn_selected_on_disabled_smartisanos_light",
        0x01080280: "btn_selected_on_pressed_smartisanos_light",
        0x01080281: "btn_selected_on_smartisanos_light",
    }
    for item in selector.element.child:
        drawable = attribute(item.element, "drawable")
        old_id = drawable.compiled_item.ref.id
        original = stock_entries[old_id & 0xFFFF]
        assert original.name == expected.pop(old_id)
        assert all(entry.name != original.name for entry in drawables.entry)
        entry_id += 1
        target = drawables.entry.add(name=original.name)
        target.entry_id.id = entry_id
        target.config_value.extend(original.config_value)
        for config in target.config_value:
            config.value.ClearField("source")
            path = config.value.item.file.path
            assert path and path not in resources.namelist()
            files[path] = platform.read(path)
        drawable.compiled_item.ref.CopyFrom(
            Reference(id=(2 << 24) | (drawables.type_id.id << 16) | entry_id))
        drawable.ClearField("value")
    assert not expected
    files[selector_path] = selector.SerializeToString()
    files["resources.pb"] = table.SerializeToString()
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("resources", type=Path)
    parser.add_argument("platform", type=Path)
    args = parser.parse_args()
    with args.platform.open("rb") as stream:
        assert file_digest(stream, "sha256").hexdigest() == R2_PLATFORM_RESOURCES_SHA256
    platform_proto = Path(os.environ["R1_BUILD_SCRATCH"]) / "stock-framework-proto.apk"
    subprocess.run([AAPT, "convert", "--output-format", "proto", "-o", platform_proto,
                    args.platform], check=True)
    with ZipFile(platform_proto) as platform:
        prepare_manifest(args.resources, RESOURCES_SHA256, lambda root: None,
                         "r2-framework-smartisanos-res.apk",
                         partial(add_stock_drawables, platform=platform))


if __name__ == "__main__":
    main()
