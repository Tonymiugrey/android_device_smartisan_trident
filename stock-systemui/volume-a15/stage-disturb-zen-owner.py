#!/usr/bin/env python3
"""Keep automatic updates in the system's Smartisan DND bridge."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "first-matched"))
from port_r2_gallery import AAPT, canonical_smali_digest
from port_shortcuts_location import edit, prepare, replace_once


STOCK_SYSTEMUI = "9e86a32b530cd809d1c14aec387a1143ec9dd4b5482478d16ae2e9d6f41757ab"
DISTURB_UTIL = "com/android/systemui/util/DisturbUtil.smali"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("systemui", type=Path)
    parser.add_argument("framework_resources", type=Path)
    args = parser.parse_args()
    table = subprocess.check_output([AAPT, "dump", "resources", args.framework_resources],
                                    text=True)
    config_id, = re.findall(
        r"(?m)^    resource (0x[0-9a-f]+) bool/config_smartisanDisturbModeEnabled(?: |$)", table)

    def skip_legacy_zen_write(body):
        assert body.count("->setZenMode(ILandroid/net/Uri;Ljava/lang/String;)V") == 2
        anchor = "    .prologue\n"
        return replace_once(body, anchor, anchor + f"""    invoke-virtual {{p0}}, Landroid/content/Context;->getResources()Landroid/content/res/Resources;

    move-result-object v0

    const v1, {config_id}

    invoke-virtual {{v0, v1}}, Landroid/content/res/Resources;->getBoolean(I)Z

    move-result v0

    if-eqz v0, :use_legacy_zen

    return-void

    :use_legacy_zen
""")

    def patch(tree):
        edit(tree / DISTURB_UTIL, "setNotificationTypeMute(Landroid/content/Context;Z)V",
             skip_legacy_zen_write)

    prepare(args.systemui, STOCK_SYSTEMUI, patch, {DISTURB_UTIL},
            Path(os.environ["R1_BUILD_ARTIFACTS"]), Path(os.environ["R1_BUILD_SCRATCH"]),
            smali_digest=canonical_smali_digest)


if __name__ == "__main__":
    main()
