# SPDX-License-Identifier: Apache-2.0
# Import the isolated candidate using Android's product inheritance functions.
empty :=
space := $(empty) $(empty)
SRC_TARGET_DIR := build/make/target
TARGET_COPY_OUT_SYSTEM := system
TARGET_COPY_OUT_SYSTEM_EXT := system_ext
TARGET_COPY_OUT_PRODUCT := product
TARGET_COPY_OUT_VENDOR := vendor
TARGET_COPY_OUT_ODM := odm
# Default ART inputs normally initialized by build/make/core/envsetup.mk.
ART_APEX_JARS := $(addprefix com.android.art:,core-oj core-libart okhttp bouncycastle apache-xml)

include build/make/core/node_fns.mk
include build/make/core/product.mk

define soong_config_set
$(eval SOONG_CONFIG_$(strip $1)_$(strip $2) := $(strip $3))
endef

LOCAL_DIR := $(CANDIDATE)
ifeq ($(LINEAGE_PRODUCT_FILE),)
include $(CANDIDATE)/AndroidProducts.mk
else
PRODUCT_MAKEFILES := $(LINEAGE_PRODUCT_FILE)
endif
$(call import-products,$(PRODUCT_MAKEFILES))
product := PRODUCTS.$(PRODUCT_MAKEFILES)

.PHONY: check
check:
	@echo 'name=$($(product).PRODUCT_NAME)'
	@echo 'device=$($(product).PRODUCT_DEVICE)'
	@echo 'packages=$($(product).PRODUCT_PACKAGES)'
	@echo 'overlays=$($(product).PRODUCT_PACKAGE_OVERLAYS)'
	@echo 'rro_excluded_overlays=$($(product).PRODUCT_ENFORCE_RRO_EXCLUDED_OVERLAYS)'
	@echo 'pin_resource_ids=$(SOONG_CONFIG_r1_first_framework_res_preserve_private_color_ids)'
