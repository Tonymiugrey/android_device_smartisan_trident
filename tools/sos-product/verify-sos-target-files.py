"""Verify the reviewed R2 migration inputs in the SOS target-files archive."""

import argparse
from io import BytesIO
import json
from pathlib import Path
import re
from struct import unpack_from
from xml.etree import ElementTree
from zipfile import ZipFile


def read_package(outer, installed, source, core_only=False):
    with ZipFile(BytesIO(outer.read(installed))) as built, ZipFile(source) as reviewed:
        if core_only:
            relevant = re.compile(r"(?:classes\d*\.dex|AndroidManifest\.xml|resources\.arsc)")
            names = {name for name in reviewed.namelist() if relevant.fullmatch(name)}
            assert names == {name for name in built.namelist() if relevant.fullmatch(name)}
        else:
            names = set(reviewed.namelist())
            assert set(built.namelist()) == names, installed
        assert names, installed
        for name in names:
            assert built.read(name) == reviewed.read(name), (installed, name)


def dex_defines(dex, descriptor):
    def uint(offset):
        return unpack_from("<I", dex, offset)[0]

    strings, types, classes = uint(60), uint(68), uint(100)
    for index in range(uint(96)):
        type_index = uint(classes + 32 * index)
        string_index = uint(types + 4 * type_index)
        start = uint(strings + 4 * string_index)
        while dex[start] & 0x80:
            start += 1
        start += 1
        if dex[start:dex.index(b"\x00", start)] == descriptor:
            return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target_files", type=Path)
    parser.add_argument("release_inputs", type=Path)
    args = parser.parse_args()
    with ZipFile(args.target_files) as package:
        names = set(package.namelist())
        properties = package.read("SYSTEM/build.prop").decode().splitlines()
        assert {"ro.build.flavor=sos_trident-userdebug", "ro.build.product=trident",
                "ro.build.version.sdk=35"} <= set(properties)
        partitions = set(package.read("META/ab_partitions.txt").decode().splitlines())
        assert {"boot", "vbmeta", "system", "vendor"} <= partitions
        assert not any(name.endswith("/SmartisanR2FolderFramework.jar") for name in names)
        assert not any(name.endswith("/R2SmartisanLocalGallery.apk") for name in names)

        def installed(*choices):
            matches = [name for name in choices if name in names]
            assert len(matches) == 1, matches or choices
            return matches[0]

        ext = ("SYSTEM/system_ext", "SYSTEM_EXT")
        product = ("SYSTEM/product", "PRODUCT")
        gallery = installed(*(f"{p}/app/R2FoundationGallery/R2FoundationGallery.apk"
                              for p in product))
        recorder = installed(*(f"{p}/app/R2FoundationScreenRecorder/R1DarwinScreenRecorder.apk"
                                for p in ext))
        library = installed(*(f"{p}/framework/SmartisanR2FoundationFramework.jar" for p in ext))
        resources = "SYSTEM/etc/smartisan-ui/r2-framework-smartisanos-res.apk"
        for name, source, core_only in (
            (gallery, "R2GallerySmartisan.apk", True),
            (recorder, "recorder/R1DarwinScreenRecorder.apk", True),
            (library, "smartisanos.jar", False),
            (resources, "r2-framework-smartisanos-res.apk", False),
        ):
            read_package(package, name, args.release_inputs / source, core_only)
        with ZipFile(BytesIO(package.read(library))) as shared:
            dexes = [shared.read(name) for name in shared.namelist()
                     if re.fullmatch(r"classes\d*\.dex", name)]
            for descriptor in (b"Lsmartisanos/api/IntentSmt;",
                               b"Lsmartisanos/view/animation/TweenInterpolator;",
                               b"Lsmartisanos/api/TextViewSmt;",
                               b"Lsmartisanos/app/ResolverDialog;"):
                assert any(dex_defines(dex, descriptor) for dex in dexes), descriptor
        library_xml = installed(*(f"{p}/etc/permissions/r2-foundation-smartisanos.folder.xml"
                                  for p in ext))
        defaults = installed(*(f"{p}/etc/default-permissions/r2-foundation-recorder-default-permissions.xml"
                                for p in ext))
        assert ElementTree.fromstring(package.read(library_xml)).find("library").attrib == {
            "name": "smartisanos.folder",
            "file": "/system_ext/framework/SmartisanR2FoundationFramework.jar",
        }
        assert ElementTree.fromstring(package.read(defaults)).find(
            "exception[@package='com.smartisanos.screenrecorder']/permission"
        ).attrib == {"name": "android.permission.POST_NOTIFICATIONS", "fixed": "false"}

    print(json.dumps({"product": "sos_trident", "device": "trident",
                      "ab_partitions": sorted(partitions),
                      "verified_members": [gallery, recorder, library, resources,
                                           library_xml, defaults]}, indent=2))


if __name__ == "__main__":
    main()
