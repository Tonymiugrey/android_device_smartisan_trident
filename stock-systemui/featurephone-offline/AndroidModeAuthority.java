import android.Manifest;
import android.content.Context;
import android.os.Binder;
import android.os.UserHandle;
import java.util.function.BooleanSupplier;

/** Must be called before clearing the Binder caller's identity; no new grants/permissions. */
final class AndroidModeAuthority implements OwnerModeBackend.Authority {
    private final Context context;
    private final BooleanSupplier originalPolicyAndLiveOwnerAndRecording;
    AndroidModeAuthority(Context context, BooleanSupplier exactAdmission) {
        this.context = context;
        originalPolicyAndLiveOwnerAndRecording = exactAdmission;
    }
    public void enforceDevicePowerAndOwner() {
        context.enforceCallingOrSelfPermission(Manifest.permission.DEVICE_POWER, "owner feature mode");
        if (UserHandle.getUserId(Binder.getCallingUid()) != UserHandle.USER_SYSTEM)
            throw new SecurityException("not owner user");
    }
    public boolean canCommit() { return originalPolicyAndLiveOwnerAndRecording.getAsBoolean(); }
}
