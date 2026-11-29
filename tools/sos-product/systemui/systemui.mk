# SPDX-License-Identifier: Apache-2.0
PRODUCT_PACKAGES += R1FoundationSystemUI

r1_foundation_systemui_overlay := $(patsubst %/,%,$(dir $(lastword $(MAKEFILE_LIST))))/overlay
PRODUCT_PACKAGE_OVERLAYS += $(r1_foundation_systemui_overlay)
PRODUCT_ENFORCE_RRO_EXCLUDED_OVERLAYS += $(r1_foundation_systemui_overlay)

$(call soong_config_set,r1_first_framework_res,preserve_private_color_ids,true)
