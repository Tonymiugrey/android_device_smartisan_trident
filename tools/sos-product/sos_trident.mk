# SPDX-License-Identifier: Apache-2.0
r1_foundation_product_path := $(patsubst %/,%,$(dir $(lastword $(MAKEFILE_LIST))))

$(call inherit-product,$(r1_foundation_product_path)/r1_hardware.mk)
$(call inherit-product,$(r1_foundation_product_path)/gallery.mk)
$(call inherit-product,$(r1_foundation_product_path)/keyguard/keyguard.mk)
$(call inherit-product,$(r1_foundation_product_path)/recorder/recorder.mk)
$(call inherit-product,$(r1_foundation_product_path)/systemui/systemui.mk)
# The selected Android platform keeps the Lineage SDK system-server JAR.
$(call inherit-product,vendor/lineage/config/lineage_sdk_common.mk)
$(call inherit-product,device/smartisan/trident/stock-systemui/first-matched/task-transition.mk)
$(call inherit-product,device/smartisan/trident/audio/stock-r1/product.mk)
$(call inherit-product,device/smartisan/trident/stock-media/product.mk)

# LineageActivityManager reads lineagesettings while installing system providers.
PRODUCT_PACKAGES += \
    R1FoundationScreenshotEditor \
    LineageSettingsProvider

PRODUCT_RELEASE_CONFIG_MAPS += device/smartisan/trident/stock-systemui/release/release_config_map.textproto

# SDM845 hostapd uses the CAF qcwcn driver from the existing R1 hardware stack.
PRODUCT_SOONG_NAMESPACES += hardware/qcom-caf/wlan

PRODUCT_NAME := sos_trident
PRODUCT_DEVICE := trident
PRODUCT_BRAND := Smartisan
PRODUCT_MODEL := R1
PRODUCT_MANUFACTURER := Smartisan
PRODUCT_SYSTEM_NAME := trident
