# This suite is attached to the source tree as its tests/ submodule.
A20_SOURCE_ROOT ?= $(abspath ..)
.DEFAULT_GOAL := help
.PHONY: help list nightly release
help list:
	$(MAKE) -C "$(A20_SOURCE_ROOT)" tests-help
nightly:
	$(MAKE) -C "$(A20_SOURCE_ROOT)" tests-nightly
release:
	$(MAKE) -C "$(A20_SOURCE_ROOT)" tests-release
# GNU make's jobserver is preserved for delegated targets.
%:
	$(MAKE) -C "$(A20_SOURCE_ROOT)" $@
