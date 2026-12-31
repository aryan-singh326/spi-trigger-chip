SIM ?= icarus
FST ?= -fst
TOPLEVEL_LANG ?= verilog
SRC = $(CURDIR)/../../src
VERILOG_SOURCES = $(SRC)/spi_rx.v $(SRC)/matcher.v $(SRC)/trigger.v $(CURDIR)/tb_core.v
COCOTB_TOPLEVEL = tb_core
COCOTB_TEST_MODULES = test_core
include $(shell cocotb-config --makefiles)/Makefile.sim
