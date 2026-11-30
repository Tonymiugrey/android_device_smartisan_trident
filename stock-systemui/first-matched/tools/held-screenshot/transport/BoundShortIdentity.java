package com.android.systemui.screenshot.r1port;

import android.os.IBinder;
import android.os.Message;
import com.android.internal.util.R1ScreenshotOwnerProof;
import com.android.internal.util.ScreenshotRequest;

/** For the original short owner: immutable both values, never infer from foreground. */
public final class BoundShortIdentity {
    private final IBinder proof;
    private final int requestedUser;
    private BoundShortIdentity(IBinder proof,int requestedUser) {
        this.proof=proof; this.requestedUser=requestedUser;
    }
    public static BoundShortIdentity read(Message m) {
        if (m.arg2!=R1ScreenshotOwnerProof.MARKER) return null;
        if (!(m.obj instanceof ScreenshotRequest)) return new BoundShortIdentity(null,-1);
        final ScreenshotRequest r=(ScreenshotRequest)m.obj;
        return new BoundShortIdentity(R1ScreenshotOwnerProof.read(m),r.getUserId());
    }
    /** Only call from original screenshot worker, never the receive or UI Handler. */
    public boolean valid(int boundTicketUser) {
        return R1ScreenshotOwnerProof.valid(proof,requestedUser,boundTicketUser);
    }
}
