"""Resolve the SOS Soong graph using a separate working tree and SSD output."""

import json
import os
from pathlib import Path
import re
import shlex
from shutil import copy2, copytree
import subprocess
import sys


checkout = Path.cwd()
inputs = Path(sys.argv[1]).resolve()
work = Path(os.environ["R1_BUILD_SCRATCH"]) / "soong-src"
work.mkdir()
patches = sorted((inputs / "frameworks-base").glob("*.patch"))
framework_files = set()
for patch in patches:
    framework_files.update(Path("frameworks/base") / path for path in
                           re.findall(r"^\+\+\+ b/(.+)$", patch.read_text(), re.MULTILINE))
for ids in (inputs / "frameworks-base").glob("*.txt"):
    framework_files.add(Path("frameworks/base/core/res") / ids.name)

product = Path("device/smartisan/trident-foundation")
board = Path("device/smartisan/trident/BoardConfig.mk")
materialized = {product, board, *framework_files}
parents = {parent for path in materialized for parent in path.parents}
root_excludes = {"out", ".repo", ".git", ".out-dir", ".find-ignore", "buildspec.mk"}


def stage_directory(relative):
    for node in (checkout / relative).iterdir():
        path = relative / node.name
        if (relative == Path(".") and node.name in root_excludes) or node.name == ".git":
            continue
        target = work / path
        if path in materialized:
            if node.is_file():
                copy2(node, target)
            continue
        if path in parents:
            target.mkdir()
            stage_directory(path)
        else:
            target.symlink_to(node, target_is_directory=node.is_dir())


stage_directory(Path("."))
copytree(inputs / product, work / product)
subprocess.run(["git", "apply", inputs / "trident-board-sos.patch"],
               cwd=work / board.parent, check=True)
base = work / "frameworks/base"
for ids in (inputs / "frameworks-base").glob("*.txt"):
    copy2(ids, base / "core/res" / ids.name)
for patch in patches:
    applied = subprocess.run(["git", "apply", "--reverse", "--check", patch], cwd=base,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if applied.returncode:
        subprocess.run(["git", "apply", "--check", patch], cwd=base, check=True)
        subprocess.run(["git", "apply", patch], cwd=base, check=True)

out = work / "out"
(out / "soong/.temp").mkdir(parents=True)
paths = out / ".module_paths"
paths.mkdir()
old_paths = checkout / "out/.module_paths"
for name in ("AndroidProducts.mk", "Android.bp"):
    ref = (old_paths / f"{name}.list").read_text().splitlines()
    additions = (str(path.relative_to(work)) for path in (work / product).rglob(name))
    (paths / f"{name}.list").write_text("\n".join(sorted({*ref, *additions})) + "\n")
(out / "release-config").symlink_to(checkout / "out/release-config")
copy2(checkout / "out/build_date.txt", out / "build_date.txt")

environment = dict(os.environ, OUT_DIR="out", TARGET_PRODUCT="sos_trident",
                   TARGET_BUILD_VARIANT="userdebug", TARGET_RELEASE="bp1a",
                   CALLED_FROM_SETUP="true", WRITE_SOONG_VARIABLES="true",
                   BUILD_DATETIME_FILE="out/build_date.txt", DUMP_MANY_VARS="TARGET_PRODUCT")
config = [checkout / "prebuilts/build-tools/linux-x86/bin/ckati", "-f",
          "build/make/core/config.mk", "dump-many-vars", "MAKECMDGOALS="]
release_key = "PRODUCT_RELEASE_CONFIG_MAPS"
release = subprocess.check_output(config, cwd=work, text=True, env=dict(
    environment, DUMP_MANY_VARS=release_key, WRITE_SOONG_VARIABLES="false"))
release_maps = next(line.split("=", 1)[1] for line in release.splitlines()
                    if line.startswith(f"{release_key}="))
environment[release_key] = " ".join(shlex.split(release_maps))
subprocess.run(config, cwd=work, env=environment, check=True)

# The Soong-only graph does not carry Make's kernel-release handoff rule.
kernel_output = checkout / "out/target/product/trident/obj/KERNEL_OBJ/include/config/kernel.release"
kernel_input = checkout / "out/soong/dexpreopt/kernel_version_for_uffd_gc.txt"
assert kernel_output.read_text().strip() == kernel_input.read_text().strip()
(out / "soong/dexpreopt").mkdir()
copy2(kernel_input, out / "soong/dexpreopt" / kernel_input.name)

old_env = checkout / "out/soong/soong.environment.used.lineage_trident.build"
soong_env = {entry["Key"]: entry["Value"].replace(str(checkout), str(work))
             for entry in json.loads(old_env.read_text())}
soong_env.update(OUT_DIR="out", TARGET_RELEASE="bp1a", BUILD_DATETIME_FILE="out/build_date.txt",
                 LOG_DIR=str(Path(os.environ["R1_BUILD_OUTPUT"])))
soong_env.pop("ALLOW_MISSING_DEPENDENCIES", None)
env_file = out / "soong/soong.environment.available"
env_file.write_text(json.dumps([{"Key": key, "Value": value} for key, value in soong_env.items()]))
binary = checkout / "out/host/linux-x86/bin/soong_build"
graph = out / "soong/build.sos_trident.ninja"
go_environment = {"GOMAXPROCS": "8", "GOMEMLIMIT": "16GiB", "TMPDIR": os.environ["TMPDIR"]}
subprocess.run([binary, "--top", work, "--soong_out", "out/soong", "--out", "out",
                "--soong_variables", "out/soong/soong.sos_trident.variables",
                "-o", "out/soong/build.sos_trident.ninja", "-l", "out/.module_paths/Android.bp.list",
                "--available_env", "out/soong/soong.environment.available",
                "--used_env", "out/soong/soong.environment.used.sos_trident", "Android.bp"],
               cwd=work, env=go_environment, check=True)

assert graph.stat().st_size > 0
print(f"PASS isolated Soong graph: {graph}")
