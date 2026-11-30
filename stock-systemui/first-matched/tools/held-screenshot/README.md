# R1 held screenshot menu

The source replay extends the reviewed, owner-bound R1 crop controller. `stock-patches/crop-transport.patch` applies only the reviewed class changes to the pinned SystemUI DEX. `transport/` retains the authored crop transport and Android 15 capture policy adaptations. The shell, doodle and scroll scripts replay on those exact inputs.

- The shell uses the original button, background selectors, transitions and renderer. Save checks the source region and session ownership before accepting the stock bitmap. The output dimensions must match the shell or unframed crop selected by the user.
- Doodle uses the original menu and rolling editor buttons and the existing `EditorSessions` broker to start the separately packaged `PhotoEditor3`. Each takes the one-shot action from the same held session as Save and commits only the editor's returned pixels. Rolling hands the composited bitmap to the broker under a valid native lease and releases the lease once the broker has copied it.
- Rolling uses the original button and same-process compositor. It probes Android 15 ScrollCapture before attaching the menu. Discovery reports support while the lease is suspended. When selected, the menu hides and waits for the original source to regain focus before starting pixel acquisition. The session saves or shares the compositor result only while the native lease remains valid.

SOS 7.2.0.3 handles Back in `ScreenshotFrameLayout.dispatchKeyEvent` and calls `disappearScreamShotView`. The paired native lease suspends while the exact secure and focusable menu holds focus. The SystemUI adapter clears the inherited nonfocusable flag so the original key dispatcher can close the session. Android 15 retains the exact original window identity throughout the transition. Physical Back and gesture navigation still need device verification.

The factory interactive menu includes Share and Scan QR in both portrait and landscape. It binds Share during menu initialization and enables it after setup. The QR button is present when the menu opens and starts decoding only when pressed. These two held-menu adjuncts remain hidden in this profile. Direct sharing of a new held selection was outside this review. The original QR result flow can launch external app or product lookups and needs a separate review before exposure. The existing committed-image sharing and editor result flow retain their scoped checks.

## Product assembly

`assemble_menu.py` takes the exact formal R1 SystemUI APK with SHA-256 beginning `9e86a32b`. Run it with the unified build launcher from the workspace root. The only package input is that APK. The script derives the reviewed crop classes from its primary DEX, compiles with the shipped platform toolchain and emits `R1FoundationSystemUI-held-unsigned.apk` for the existing platform-signed import.

```sh
python3 project/scripts/r1-build.py --name r1-held-screenshot run python3 -B \
  device/smartisan/trident/stock-systemui/first-matched/tools/held-screenshot/assemble_menu.py \
  /absolute/path/to/R1FirstMatchedSystemUI.apk
```

The output changes the primary DEX, adds one screenshot-only DEX and appends one private SystemUI provider. The existing screenshot editor package is required alongside it. Compiler-only SystemUI interfaces are stored in `compiler-interfaces/`. The Framework owner proof is extracted from its patch for compilation. These compiler inputs are excluded from the APK.

Apply `framework.patch`, `services.patch` and `held-preview-lease.patch` from `frameworks/base/services/core/java/com/android/server/policy/patches/r1-held-screenshot/` in the same build tree. To opt in on the paired review product, apply `activation-policy.patch` from the trident device repository root and set `PRODUCT_PRODUCT_PROPERTIES += ro.sos.r1_screenshot_chord=true` in the review product. The flag reads use the device's private product SELinux policy.

The focusable candidate was assembled in `sources/build-state/trident/runs/20261130T144557324530Z-r1-held-screenshot-focusable-final/`. The build checked 53 initial and focus-transition cases against the actual patched lease source with host boundary doubles. APK readback preserved 4,408 unrelated primary-Dex classes and all other original resources and secondary DEX entries. The 76 companion classes had no collisions and the candidate passed 16 KiB alignment.

The ARM64 ART check in `20261130T144658722311Z-r1-held-focusable-paired-art/` used the compiled ScreenCast and held-key owner-proof Framework. The formal and focusable APKs both produced 3,372 verifier rows, with zero additional diagnostics or hard failures. The actual window suspension transition still needs the matching Services build and on-device checks.
