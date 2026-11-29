"""Compare an APK candidate against its input on the Android 15 boot class path."""

from collections import Counter
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys


command, before, after = map(Path, sys.argv[1:4])
expected_class = (sys.argv[4] if len(sys.argv) == 5
                  else "com.smartisanos.keyguard.R1FingerprintSession")
args = shlex.split(command.read_text())
runtime = next(arg.split("=", 1)[1] for arg in args if arg.startswith("--android-root="))
out = Path(os.environ["R1_BUILD_OUTPUT"])
diagnostic = re.compile(
    r"unresolved|illegal class access|verification failures|failed verification|"
    r"could not resolve|unable to resolve", re.I)


def verify(label, apk):
    stage = out / label
    stage.mkdir()
    replacements = {
        "--dex-file": str(apk),
        "--oat-file": str(stage / "verify.odex"),
        "--boot-image": str(stage / "missing/boot.art"),
    }
    cmd = [f"{arg.split('=', 1)[0]}={replacements[arg.split('=', 1)[0]]}"
           if arg.split("=", 1)[0] in replacements else arg for arg in args]
    env = dict(os.environ, ANDROID_ROOT=runtime, ANDROID_DATA=str(stage),
               ANDROID_TZDATA_ROOT=runtime + "/com.android.tzdata",
               ANDROID_I18N_ROOT=runtime + "/com.android.i18n", LD_LIBRARY_PATH=runtime + "/lib64")
    with (stage / "art.log").open("w+") as log:
        result = subprocess.run(cmd, env=env, stdout=log, stderr=subprocess.STDOUT)
        log.seek(0)
        contents = log.read()
    if result.returncode != 0:
        raise RuntimeError(f"ART failed for {label}: {stage / 'art.log'}")
    if label == "candidate":
        assert re.search("class: " + re.escape(expected_class) + "$", contents, re.M)
    return Counter(re.sub(r"\[0x[0-9a-f]+\]", "[offset]", line.split("dex2oatd64: ", 1)[-1],
                          flags=re.I)
                   for line in contents.splitlines() if diagnostic.search(line))


old = verify("baseline", before)
new = verify("candidate", after)
delta = new - old
summary = {"before": old.total(), "after": new.total(), "new": delta.total(),
           "resolved": (old - new).total()}
(out / "verification-delta.json").write_text(json.dumps(summary, indent=2) + "\n")
print(summary)
assert not delta, list(delta)[:8]
