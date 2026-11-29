# SPDX-License-Identifier: Apache-2.0
PRODUCT_PACKAGES += R1FoundationKeyguard

r1_foundation_keyguard_overlay := $(patsubst %/,%,$(dir $(lastword $(MAKEFILE_LIST))))/overlay
PRODUCT_PACKAGE_OVERLAYS += $(r1_foundation_keyguard_overlay)
PRODUCT_ENFORCE_RRO_EXCLUDED_OVERLAYS += $(r1_foundation_keyguard_overlay)
