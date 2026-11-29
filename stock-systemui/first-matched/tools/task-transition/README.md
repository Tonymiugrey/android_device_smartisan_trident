# R1 任务开关动画

适用基线为 R1 构建 `1795892026` 的在机 SystemUI `dab360ab9082…`。截图磁贴候选 `9e86a32b530c…` 使用相同的 `classes8.dex`。

- `task-animation.smali.patch` 包含匹配版 SystemUI 的入口和两个动画选择方法，使用系统实际加载的重定位 Flags 类。
- `task-animation-helpers.java.patch` 保留这两个方法的 Java 实现，供迁回 WMShell 源码时参考。SystemUI 预置 APK 的现有构建需要上面的 smali 补丁及其入口。
- `RESOURCES.txt` 记录在机 Framework 资源 ID。`sos_trident` 通过 `first-matched/task-transition.mk` 选择首版 SystemUI 测试产品已用的 overlay，成包后从 `framework-res.apk` 确认开关为 true。

从工作区根目录复现已验证的 DEX。输入是从匹配版 SystemUI 提取的原始参考字节码，输出目录需为工件目录中新路径。

```bash
python3 -B project/scripts/r1-build.py --name r1-task-transition run bash -c '
  python3 -B device/smartisan/trident/stock-systemui/first-matched/tools/task-transition/rebuild-dex.py \
    . ../references/analysis/trident-systemui-task-transition/classes8-base.dex \
    "$R1_BUILD_ARTIFACTS/task-transition"
'
```

参考 DEX 来源为当时的 `SystemUI-MATCHED-TEST-INPUT-UNSIGNED.apk`，APK SHA-256 为 `3947ac4803e1a800957263ed24407d451568e148f2373c33506775fd5d5af61b`。脚本也接受原始 APK。脚本已复现 SHA-256 为 `5cbc07f197734a779f0e43b31bfb0cfead463ebba03df7f197095e0cfee2e75b` 的新版 DEX，与在机 APK 内成员一致。
