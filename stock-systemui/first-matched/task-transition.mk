# SPDX-License-Identifier: Apache-2.0
r1_sos_task_transition_overlay := device/smartisan/trident/stock-systemui/first-matched/transition-overlay
PRODUCT_PACKAGE_OVERLAYS += $(r1_sos_task_transition_overlay)
PRODUCT_ENFORCE_RRO_EXCLUDED_OVERLAYS += $(r1_sos_task_transition_overlay)
