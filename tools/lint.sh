#!/bin/sh
verilator --lint-only -Wall -Wno-DECLFILENAME --top-module tt_um_example src/*.v
