# Copyright (C) 2026 Smartisan OS Modern
# SPDX-License-Identifier: Apache-2.0

ifeq ($(TARGET_DEVICE),trident)

LOCAL_PATH := $(call my-dir)

include $(CLEAR_VARS)
LOCAL_MODULE := SmartisanFontsConfig
LOCAL_MODULE_CLASS := ETC
LOCAL_MODULE_STEM := fonts_customization.xml
LOCAL_SRC_FILES := fonts_customization.xml
LOCAL_MODULE_PATH := $(TARGET_OUT_PRODUCT_ETC)
LOCAL_OVERRIDES_MODULES := fonts_customization.xml
include $(BUILD_PREBUILT)

endif
