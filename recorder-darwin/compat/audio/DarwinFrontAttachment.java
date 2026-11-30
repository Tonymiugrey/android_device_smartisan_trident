package com.smartisanos.screenrecorder.a15;

import android.view.View;

/** Posts the stock camera show operation after the exact window root has attached. */
public final class DarwinFrontAttachment {
    public interface Owner {
        void showAttachedFront(View root);
    }

    private DarwinFrontAttachment() {}

    public static boolean showAfterAttach(View root, Owner owner) {
        return root.post(() -> {
            if (root.isAttachedToWindow()) {
                owner.showAttachedFront(root);
            }
        });
    }
}
