#!/usr/bin/env python3
"""Rebuild the exact R1 task-transition DEX from its matched APK."""

import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
from zipfile import ZipFile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lineage", type=Path)
    parser.add_argument("base_input", type=Path, help="matched SystemUI APK or its original classes8.dex")
    parser.add_argument("work_dir", type=Path, help="a new offline output directory")
    args = parser.parse_args()

    if args.base_input.suffix == ".dex":
        original = args.base_input.read_bytes()
    else:
        with ZipFile(args.base_input) as apk:
            original = apk.read("classes8.dex")
    if sha256(original).hexdigest() != "d72312257d9d9a0d13b738ec85fb3b8f1e60a449cc3d6e1f570997fb543e67b8":
        parser.error("classes8.dex does not match the expected SystemUI input")

    tools = args.lineage / "prebuilts/extract-tools/common/smali"
    source_patch = Path(__file__).with_name("task-animation.smali.patch").resolve()
    args.work_dir.mkdir()
    original_path = args.work_dir / "base.dex"
    original_path.write_bytes(original)
    source_dir = args.work_dir / "smali"
    output = args.work_dir / "classes8.dex"
    java = ["java", "-XX:-UsePerfData", "-Xmx350m", "-jar"]
    subprocess.run(
        [*java, tools / "baksmali.jar", "d", "-a", "35", "-j", "1", original_path, "-o", source_dir],
        check=True,
    )
    subprocess.run(
        ["patch", "--batch", "--forward", "--fuzz=0", "-p1", "-i", source_patch],
        cwd=source_dir,
        check=True,
    )
    subprocess.run(
        [*java, tools / "smali.jar", "a", "-a", "35", "-j", "1", source_dir, "-o", output],
        check=True,
    )
    digest = sha256(output.read_bytes()).hexdigest()
    if digest != "5cbc07f197734a779f0e43b31bfb0cfead463ebba03df7f197095e0cfee2e75b":
        raise SystemExit(f"Unexpected rebuilt DEX SHA-256: {digest}")
    print(f"{digest}  {output}")


if __name__ == "__main__":
    main()
