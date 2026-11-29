package smartisanos.app;

import android.content.Context;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.os.UserHandle;
import android.os.UserManager;

import java.util.Collections;
import java.util.List;

/** Adapts the original resolver's app-clone lookup to Android profiles. */
final class StockResolverProfiles {
    private StockResolverProfiles() {}

    static int findCloneUserId(Context context) {
        UserManager users = context.getSystemService(UserManager.class);
        if (users == null) {
            return -1;
        }
        for (UserHandle profile : users.getUserProfiles()) {
            try {
                // Resolve the profile even when Gallery itself is absent in that user.
                UserManager profileUsers = context.createPackageContextAsUser("android", 0, profile)
                        .getSystemService(UserManager.class);
                if (profileUsers != null && profileUsers.isCloneProfile()) {
                    return profile.getIdentifier();
                }
            } catch (PackageManager.NameNotFoundException | SecurityException unavailable) {
                // The profile may have changed while the chooser was opening.
            }
        }
        return -1;
    }

    static List<PackageInfo> getInstalledPackages(Context context, int cloneUserId) {
        try {
            return context.getPackageManager().getInstalledPackagesAsUser(0, cloneUserId);
        } catch (SecurityException denied) {
            // Android retains the authority to deny access to another profile's packages.
            return Collections.emptyList();
        }
    }
}
