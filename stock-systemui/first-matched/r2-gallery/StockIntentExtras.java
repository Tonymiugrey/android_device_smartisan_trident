package smartisanos.api;

import android.content.Intent;
import android.os.Bundle;

/** Carries the separate SOS intent extras using Android's existing parcel format. */
final class StockIntentExtras {
    private static final String EXTRA_SMARTISAN = "com.smartisanos.intent.extra.SMT_EXTRAS";

    private StockIntentExtras() {}

    static String getSmtStringExtra(Intent intent, String name) {
        Bundle extras = intent.getBundleExtra(EXTRA_SMARTISAN);
        return extras == null ? null : extras.getString(name);
    }

    static Intent putSmtExtra(Intent intent, String name, String value) {
        Bundle extras = copyExtras(intent);
        extras.putString(name, value);
        return intent.putExtra(EXTRA_SMARTISAN, extras);
    }

    static Intent putSmtExtra(Intent intent, String name, int value) {
        Bundle extras = copyExtras(intent);
        extras.putInt(name, value);
        return intent.putExtra(EXTRA_SMARTISAN, extras);
    }

    static Intent putSmtExtra(Intent intent, String name, boolean value) {
        Bundle extras = copyExtras(intent);
        extras.putBoolean(name, value);
        return intent.putExtra(EXTRA_SMARTISAN, extras);
    }

    private static Bundle copyExtras(Intent intent) {
        Bundle extras = intent.getBundleExtra(EXTRA_SMARTISAN);
        return extras == null ? new Bundle() : new Bundle(extras);
    }
}
