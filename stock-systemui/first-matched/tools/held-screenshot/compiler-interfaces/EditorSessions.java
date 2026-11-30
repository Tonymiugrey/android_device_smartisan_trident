package com.android.systemui.screenshot.r1port;
public final class EditorSessions {
        public interface Owner {
            android.content.Context context(); int displayId(); boolean mayContinue();
            boolean mayShareCommitted(android.net.Uri exact);
            void edited(android.graphics.Bitmap bitmap,boolean share); void cancelled();
        }
        public static void attach(Object anchor, Owner owner) {}
        public static void detach(Object anchor) {}
        public static boolean start(Object anchor, android.graphics.Bitmap bitmap, boolean scroll) {
            return false;
        }
    }
