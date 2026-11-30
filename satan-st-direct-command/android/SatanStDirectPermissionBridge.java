package com.ncrox.satanachia;

import android.app.Activity;

/** @deprecated Compatibility shim; the hardened bridge owns the sole socket server. */
@Deprecated
public final class SatanStDirectPermissionBridge {
    public static final String SOCKET_NAME = SatanStPermissionBridge.SOCKET_NAME;

    private SatanStDirectPermissionBridge() {}

    public static void onActivityResumed(Activity activity) {
        SatanStPermissionBridge.onActivityResumed(activity);
    }

    public static void onActivityPaused(Activity activity) {
        SatanStPermissionBridge.onActivityPaused(activity);
    }

    public static void onActivityDestroyed(Activity activity) {
        SatanStPermissionBridge.onActivityDestroyed(activity);
    }
}
