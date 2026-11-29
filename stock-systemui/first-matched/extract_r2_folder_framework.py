"""Extract the original R2 SOS 8.5.3 framework methods used by Gallery."""

import argparse
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZIP_STORED, ZipFile, ZipInfo

sys.dont_write_bytecode = True
from port_shortcuts_location import JAVA, SMALI, replace_once


STOCK_SHA256 = "73f75f1391d581ec0457562047bea99a61b75387b7782b6aba44f442987deaa7"
FRAMEWORK_SHA256 = "4f330a8f8383ae174d17df9a4ec1d78b8131aaa01e39bb6a6ac4d36f2162eb27"
RESOURCES_SHA256 = "121a762867be00a65c3781e30c6d14f44ffe64f0f1281b75d90589a8289ebe42"
CLASSES = ("Folder", "Folder$1", "FolderContentProvider")
DESCRIPTORS = ",".join(f"Lsmartisanos/content/{name};" for name in CLASSES)
INTENT = "Lsmartisanos/api/IntentSmt;"
SETTINGS = "Lsmartisanos/util/SettingsUtil;"


def disassemble(source, output, descriptors, classes):
    subprocess.run([JAVA, "-jar", SMALI / "baksmali.jar", "disassemble",
                    "--api", "30", "--sequential-labels", "--classes", descriptors,
                    source, "-o", output],
                   check=True)
    files = {path.stem: path for path in output.rglob("*.smali")}
    if files.keys() != set(classes):
        raise ValueError(f"Unexpected R2 framework classes: {files.keys()}")
    return files


def select_methods(code, signatures):
    header = [line for line in code.splitlines()
              if line.startswith((".class ", ".super ", ".source "))]
    methods = []
    for signature in signatures:
        pattern = rf"(?ms)^\.method {re.escape(signature)}$.*?^\.end method$"
        method, = re.findall(pattern, code)
        methods.append(method)
    return "\n".join(header) + "\n\n" + "\n\n".join(methods) + "\n"


def extract_gallery_intent(framework, work, output):
    with framework.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != FRAMEWORK_SHA256:
            raise ValueError(f"Unexpected R2 framework input: {framework}")
    files = disassemble(f"{framework}/classes4.dex", work, INTENT, ("IntentSmt",))
    methods = ("get_ACTION_STATUS_BAR_CLICKED", "get_EXTRA_SMARTISAN_ANIM_RESOURCE_ID")
    code = select_methods(files["IntentSmt"].read_text(), [
        f"public static final {name}()Ljava/lang/String;" for name in methods
    ])
    if "invoke-" in code:
        raise ValueError("Expected constant Intent getters")
    path = output / "smartisanos/api/IntentSmt.smali"
    path.parent.mkdir()
    path.write_text(code)
    return path


def extract_gallery_settings(framework, resources, work, output):
    with resources.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != RESOURCES_SHA256:
            raise ValueError(f"Unexpected R2 resource input: {resources}")
    table = subprocess.check_output(
        ["out/host/linux-x86/bin/aapt2", "dump", "resources", resources], text=True)
    entry, = re.findall(
        r"array/accessibility_talkback_apps PUBLIC\n *\(\) \(array\) size=5\n *(\[[^\]]+\])",
        table)
    services = json.loads(entry)
    if len(services) != 5 or not all(isinstance(service, str) for service in services):
        raise ValueError("Unexpected original accessibility service array")

    files = disassemble(framework, work, SETTINGS, ("SettingsUtil",))
    code = select_methods(files["SettingsUtil"].read_text(), [
        "public static isAccessibilityEnabled(Landroid/content/Context;)Z",
    ])
    start = code.index("    invoke-virtual {p0}, Landroid/content/Context;->getResources()")
    end = code.index("    .line 195\n", start)
    if "const v3, 0x20a0082" not in code[start:end] or "->getStringArray(" not in code[start:end]:
        raise ValueError("Unexpected original accessibility resource lookup")
    # Gallery does not load package 0x02. Keep its original service list and the
    # OEM test of Settings.Secure by moving only the array into this library.
    array = ["    const/4 v2, 0x5", "    new-array v2, v2, [Ljava/lang/String;"]
    for index, service in enumerate(services):
        array.extend((f"    const/4 v3, 0x{index:x}",
                      f"    const-string v5, {json.dumps(service)}",
                      "    aput-object v5, v2, v3"))
    path = output / "smartisanos/util/SettingsUtil.smali"
    path.parent.mkdir()
    path.write_text(code[:start] + "\n\n".join(array) + "\n\n" + code[end:])
    return path


def use_shared_library_classloader(code):
    # The OEM class came from the boot class path. In a shared library its
    # Parcelable must use the library loader when the extras cross Binder.
    read_folder = (
        "    invoke-virtual {p3, v2}, "
        "Landroid/os/Bundle;->getParcelable(Ljava/lang/String;)Landroid/os/Parcelable;\n"
    )
    set_classloader = (
        "    const-class v0, Lsmartisanos/content/Folder;\n\n"
        "    invoke-virtual {v0}, Ljava/lang/Class;->getClassLoader()Ljava/lang/ClassLoader;\n\n"
        "    move-result-object v0\n\n"
        "    invoke-virtual {p3, v0}, Landroid/os/Bundle;->setClassLoader(Ljava/lang/ClassLoader;)V\n\n"
    )
    for line in (".line 37", ".line 43"):
        block = f"    {line}\n{read_folder}"
        code = replace_once(code, block, f"    {line}\n{set_classloader}{read_folder}")
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--framework", type=Path, help="original R2 framework.jar for Intent getters")
    parser.add_argument("--resources", type=Path, help="original R2 framework resource APK")
    args = parser.parse_args()
    with args.source.open("rb") as source:
        if file_digest(source, "sha256").hexdigest() != STOCK_SHA256:
            raise ValueError(f"Unexpected R2 framework input: {args.source}")

    scratch = Path(os.environ["R1_BUILD_SCRATCH"])
    original = scratch / "r2-folder"
    files = disassemble(args.source, original, DESCRIPTORS, CLASSES)
    provider = "FolderContentProvider"
    files[provider].write_text(use_shared_library_classloader(files[provider].read_text()))
    descriptors = DESCRIPTORS
    if args.framework is not None:
        files["IntentSmt"] = extract_gallery_intent(args.framework, scratch / "r2-intent", original)
        descriptors = f"{descriptors},{INTENT}"
    if args.resources is not None:
        files["SettingsUtil"] = extract_gallery_settings(
            args.source, args.resources, scratch / "r2-settings", original)
        descriptors = f"{descriptors},{SETTINGS}"
    expected = {name: path.read_text() for name, path in files.items()}

    dex = scratch / "classes.dex"
    subprocess.run([JAVA, "-jar", SMALI / "smali.jar", "assemble", "--api", "30",
                    original, "-o", dex], check=True)
    readback = disassemble(dex, scratch / "readback", descriptors, files.keys())
    for name, path in readback.items():
        code = path.read_text()
        if name in {"IntentSmt", "SettingsUtil"}:
            # baksmali inserts its section heading before the first direct method.
            code = code.replace("# direct methods\n", "").replace("\n\n\n", "\n\n")
        if code != expected[name]:
            raise ValueError(f"Unexpected round-trip difference in {name}")

    jar = Path(os.environ["R1_BUILD_OUTPUT"]) / "SmartisanR2FolderFramework.jar"
    with ZipFile(jar, "x") as output:
        output.writestr(ZipInfo("classes.dex"), dex.read_bytes(), ZIP_STORED)
    print(jar)


if __name__ == "__main__":
    main()
