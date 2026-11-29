# SPDX-License-Identifier: Apache-2.0
# The SOS product still uses the validated R1 kernel, recovery and CAF HAL build setup.
ifeq ($(TARGET_PRODUCT),sos_trident)
ifeq ($(LINEAGE_BUILD),)
include vendor/lineage/config/BoardConfigLineage.mk
# The platform normally loads this policy when LINEAGE_BUILD is set.
# SOS shares the R1 vendor stack and its common policy without Lineage branding.
include device/lineage/sepolicy/common/sepolicy.mk
endif
endif
