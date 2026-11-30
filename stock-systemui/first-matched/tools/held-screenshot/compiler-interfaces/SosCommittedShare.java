package com.android.systemui.screenshot.r1port;
public final class SosCommittedShare {
        public interface Permit { boolean allows(android.net.Uri uri); }
        public static boolean show(android.content.Context context, int display, android.net.Uri uri,
                                   Permit permit) { return false; }
    }
