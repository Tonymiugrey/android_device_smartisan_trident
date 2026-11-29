"""Exercise the SOS library's generated dexpreopt rule against the built R1 baseline."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


checkout = Path.cwd()
graph = Path(sys.argv[1]).resolve()
jars = Path(sys.argv[2]).resolve()
scratch = Path(os.environ["R1_BUILD_SCRATCH"])
output = Path(os.environ["R1_BUILD_OUTPUT"])
module = "SmartisanR2FoundationFramework"
rule_name = f"m.{module}_android_common.dexpreopt.{module}"
intermediates = Path("out/soong/.intermediates/device/smartisan/trident-foundation")
library = intermediates / module / "android_common"
preopt = library / "dexpreopt" / module

with graph.open() as stream:
    for line in stream:
        if line.strip() == f"rule {rule_name}":
            command = next(stream).strip().removeprefix("command = ").replace("$$", "$")
        elif line.strip().removesuffix(" $") == rule_name:
            dependencies = []
            for line in stream:
                dependency = line.strip().removesuffix(" $")
                if dependency.startswith("description ="):
                    break
                if dependency.startswith("out/"):
                    dependencies.append(Path(dependency))
            break
assert command.startswith("mkdir -p ") and dependencies
(output / "baseline-dexpreopt-command.txt").write_text(command + "\n")

for relative in dependencies:
    path = scratch / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if relative == preopt / "product_packages.txt":
        # The module's generated product_packages rule has no context libraries.
        path.touch()
        continue
    if relative == library / f"{module}.jar":
        baseline = jars
    elif relative.is_relative_to("out/soong/host"):
        baseline = checkout / "out/host" / relative.relative_to("out/soong/host")
    else:
        baseline = checkout / relative
    assert baseline.is_file(), relative
    path.symlink_to(baseline)

# ART inserts the ISA directory at runtime and opens the image and all of its components.
images = set(re.findall(r"--boot-image=([^\s]+)", command))
assert images
for image_set in images:
    for image in image_set.split(":"):
        for arch in ("arm", "arm64"):
            relative = Path(image).parent / arch
            (scratch / relative).mkdir(parents=True, exist_ok=True)
            assert (checkout / relative / Path(image).name).is_file()
            for component in (checkout / relative).glob("boot*"):
                target = scratch / relative / component.name
                if not target.exists() and component.is_file():
                    target.symlink_to(component)

host = checkout / "out/host/linux-x86"
environment = dict(os.environ, LD_LIBRARY_PATH=str(host / "lib64"))
result = subprocess.run(["bash", "-o", "pipefail", "-c", command], cwd=scratch, env=environment,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
(output / "baseline-dexpreopt.log").write_text(result.stdout)
result.check_returncode()
assert "fall back to imageless" not in result.stdout

results = {}
for arch in ("arm", "arm64"):
    for extension in ("odex", "vdex"):
        file = scratch / preopt / "oat" / arch / f"javalib.{extension}"
        with file.open("rb") as stream:
            assert stream.read(4) == (b"vdex" if extension == "vdex" else b"\x7fELF")
            stream.seek(0)
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        results[f"{arch}/{file.name}"] = {"sha256": digest, "bytes": file.stat().st_size}

with jars.open("rb") as stream:
    jar_digest = hashlib.file_digest(stream, "sha256").hexdigest()
report = {"baseline": str(checkout), "jar_sha256": jar_digest,
          "outputs": results, "scope": "diagnostic; preopt tied to R1 baseline boot images"}
(output / "r2-library-baseline-dexpreopt.json").write_text(json.dumps(report, indent=2) + "\n")
print("PASS R2 framework dexpreopt for arm and arm64 using the existing R1 boot images")
