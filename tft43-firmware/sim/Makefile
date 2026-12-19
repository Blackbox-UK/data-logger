# PC simulator / test harness for the envlogger panel UI: make && ./sim out/
CC ?= gcc
OUT ?= out
SRC = sim_main.c sim_hw.c ../src/ui.c ../src/proto.c ../src/power.c ../src/gfx.c ../src/fonts.c

all: sim
	mkdir -p $(OUT)
	./sim $(OUT)
	python3 ppm2png.py $(OUT)

sim: $(SRC) ../src/*.h
	$(CC) -O1 -g -Wall -Wextra -Wno-unused-parameter -I../src -DFW_VERSION=\"sim\" $(SRC) -o $@

clean:
	rm -rf sim $(OUT)

.PHONY: all clean
