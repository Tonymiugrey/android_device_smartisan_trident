package smartisanos.util;

import android.view.View;
import android.view.WindowInsets;

/** Delivers the current window's navigation bar state to the original menu. */
public final class StockMenuNavigationInsets implements View.OnApplyWindowInsetsListener {
    private final NavigationBarHelper.NavigationBarStatusListener listener;

    private StockMenuNavigationInsets(
            NavigationBarHelper.NavigationBarStatusListener listener) {
        this.listener = listener;
    }

    public static void install(View decor, NavigationBarHelper.NavigationBarStatusListener listener) {
        decor.setOnApplyWindowInsetsListener(new StockMenuNavigationInsets(listener));
    }

    @Override
    public WindowInsets onApplyWindowInsets(View decor, WindowInsets insets) {
        WindowInsets remaining = decor.onApplyWindowInsets(insets);
        if (NavigationBarHelper.needAutoAdapter(decor.getContext())) {
            // WindowManager may have fitted the dialog above a visible bar already.
            listener.onApplyNavigationBarStatusChange(
                    insets.isVisible(WindowInsets.Type.navigationBars()));
        }
        return remaining;
    }
}
