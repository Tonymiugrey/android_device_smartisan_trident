# SPDX-License-Identifier: Apache-2.0
r1_foundation_product_path := $(patsubst %/,%,$(dir $(lastword $(MAKEFILE_LIST))))

$(call inherit-product,$(r1_foundation_product_path)/gallery.mk)
$(call inherit-product,$(r1_foundation_product_path)/keyguard/keyguard.mk)
$(call inherit-product,$(r1_foundation_product_path)/recorder/recorder.mk)
$(call inherit-product,$(r1_foundation_product_path)/systemui/systemui.mk)
$(call inherit-product,device/smartisan/trident/stock-systemui/first-matched/task-transition.mk)

PRODUCT_PACKAGES += R1FoundationScreenshotEditor
PRODUCT_RELEASE_CONFIG_MAPS += device/smartisan/trident/stock-systemui/release/release_config_map.textproto
