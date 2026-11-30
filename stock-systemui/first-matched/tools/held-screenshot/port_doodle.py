#!/usr/bin/env python3
"""Bind the held screenshot's stock doodle action to its authorized editor session."""

import argparse
from hashlib import sha256
from pathlib import Path


REVIEWED_FRONTEND = "07409fa161601af952543d249190f31cc3dfeded8ee552001259ad684f9f4e13"
EDITOR_BINDING = """
        final View doodle = view.findViewById(0x7f120115); // Stock screenshot doodle button.
        if (doodle != null) {
            doodle.setOnClickListener(ignored -> {
                if (!gate.confirm()) return;
                try {
                    final Bitmap pixels = (Bitmap)b.getMethod("selected", Object.class)
                            .invoke(null, ui);
                    if (pixels == null || !s.mayShowInteractive()) {
                        s.cancel();
                        return;
                    }
                    final boolean started;
                    try {
                        started = SosHeldEditor.start(ui, s, pixels, false);
                    } finally {
                        // The existing broker makes its own immutable copy synchronously.
                        pixels.recycle();
                    }
                    if (started && activeUi == ui && s.mayShowInteractive()) {
                        view.setVisibility(View.INVISIBLE);
                    } else {
                        s.cancel();
                    }
                } catch (ReflectiveOperationException | RuntimeException | LinkageError e) {
                    s.cancel();
                }
            });
            doodle.setEnabled(true);
            doodle.setVisibility(View.VISIBLE);
        }
"""


def insert_after(source, anchor, content):
    if source.count(anchor) != 1:
        raise ValueError("Reviewed frontend anchor no longer matches")
    return source.replace(anchor, anchor + content, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviewed_frontend", type=Path, help="Reviewed SosCropFrontend.java")
    parser.add_argument("output", type=Path, help="New SosCropFrontend.java for further review")
    args = parser.parse_args()
    original = args.reviewed_frontend.read_bytes()
    if sha256(original).hexdigest() != REVIEWED_FRONTEND:
        parser.error("SosCropFrontend.java is not the reviewed R1 owner-bound crop input")
    source = insert_after(
        original.decode(), "                Runnable.class, boolean.class).invoke"
        "(null, ui, s, confirm, cancel, nav);\n", EDITOR_BINDING)
    source = insert_after(source, "        if (ui == null) return;\n",
                          "        EditorSessions.detach(ui);\n")
    with args.output.open("x", encoding="utf-8") as output:
        output.write(source)


if __name__ == "__main__":
    main()
