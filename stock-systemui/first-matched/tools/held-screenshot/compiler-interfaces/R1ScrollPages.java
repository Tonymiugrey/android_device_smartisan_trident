package com.android.systemui.screenshot.scroll;
public final class R1ScrollPages {
        public interface Guard {
            android.content.Context chromeContext(); boolean mayContinue(); int displayId(); int ownerUserId();
            android.graphics.Rect originalBounds(); android.graphics.Bitmap originalBitmap();
            boolean commitLongAction(int action, android.graphics.Bitmap pixels); void abandoned();
            void attachLongUi(Object anchor);
        }
        public static final class Prepared {
            public boolean hasTarget() { return false; }
            public boolean available() { return false; }
            public void whenReady(Runnable callback) {}
            public void close() {}
            public R1ScrollPages start(R1A15ScrollClient client) throws Exception { return null; }
        }
        public static Prepared prepare(Guard g, android.view.IWindowManager wm) throws Exception {
            return null;
        }
        public boolean commitValid() { return false; } public boolean valid() { return false; }
        public void abortCommit() {} public void close() {}
    }
