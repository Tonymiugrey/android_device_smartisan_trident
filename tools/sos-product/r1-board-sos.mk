# SPDX-License-Identifier: Apache-2.0
# The SOS product still uses the validated R1 kernel, recovery and CAF HAL build setup.
ifeq ($(TARGET_PRODUCT),sos_trident)
ifeq ($(LINEAGE_BUILD),)
include vendor/lineage/config/BoardConfigLineage.mk
endif
endif
