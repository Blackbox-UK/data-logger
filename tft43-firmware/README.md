# envlogger front panel — BigTreeTech TFT43 V3.0 firmware

Firmware for the TFT43 V3.0 (STM32F207VCT6, 480×272 SSD1963, XPT2046 touch, rotary encoder) that
turns it into the MK2 logger's front panel. It renders what the Pi daemon publishes over the
panel's "RS232" header (3.3 V TTL, via a USB-to-TTL cable) and asks the daemon to start, stop or
shut down. It decides nothing about logging itself. Contract: [`../docs/TFT_PROTOCOL.md`](../docs/TFT_PROTOCOL.md).

Lineage: the hardware layer (SSD1963 on FSMC, XPT2046 bit-banged SPI, USART2, BTT bootloader
layout, touch-calibration storage) is the TFT43 Grbl pendant from
[Blackbox-UK/MKS-DLC32-CNC](https://github.com/Blackbox-UK/MKS-DLC32-CNC), GPL-3.0. The Grbl
parser and CNC screens are replaced by the envlogger protocol and screens.

## Build

One version number for the whole product: `make` reads `../VERSION`, so the output is
`build/BIGTREE_TFT43_V3.0.envlogger-<version>.bin`. GitHub Actions builds it on every push that
touches this directory (`.github/workflows/tft43.yml`) and attaches the `.bin` and the simulator
screenshots as an artifact; that is the build of record. Locally:

```
sudo apt install gcc-arm-none-eabi libnewlib-arm-none-eabi   # or the xPack toolchain
make            # firmware
make sim        # PC simulator: runs the UI against a scripted logger stream, writes sim/out/*.png
make fonts      # regenerate src/fonts.c from tools/fonts/RobotoMono-Bold.ttf (needs python3-pil)
```

`make sim` is also a test: it checks what the panel sends (hello, ping, cmd, power, screen),
that STOP and SHUTDOWN need a confirm, that a locked or sleeping panel never sends a command,
the LOCK countdown / sleep / wake rules, junk-line tolerance and link loss. Exit code = failures.

## Flashing

See [`flashing/FLASH_TFT43.md`](flashing/FLASH_TFT43.md): FAT32 microSD, the `.bin` in the root,
power the panel, 10 s. Going back to BTT's stock firmware is the same procedure with their file.

## Layout

| | |
|---|---|
| `src/main.c` | boot: clocks, LCD, touch (calibrate on first run / hold at splash), UART, main loop |
| `src/proto.c` | newline-JSON reader for the logger messages → `logger_t L`; hello/ping/cmd/screen/power out |
| `src/ui.c` | nine tab screens, confirm dialog, toast, fault jump, auto-home, PIN, encoder, lock behaviour |
| `src/power.c` | idle dim · LOGGING sleep · LOCK countdown → off · wake rules (values from `hello.power`) |
| `src/hw.c` | clocks, SysTick, GPIO, buzzer, backlight PWM (TIM4 CH1 / PD12), encoder polling |
| `src/lcd_stm32.c` | SSD1963 over FSMC, sleep in/out |
| `src/touch_stm32.c` | XPT2046, BTT-compatible calibration in flash sector 1 |
| `src/uart_stm32.c` | USART2 PA2/PA3, interrupt ring buffers |
| `src/gfx.c`, `src/fonts.c` | drawing primitives, 4-bpp Roboto Mono Bold fonts (generated from `tools/fonts/`) |
| `sim/` | PC build of ui/proto/power/gfx against stub hardware; `sim_main.c` is the test script |
| `ld/`, `vendor/` | linker script for the app at 0x08008000; CMSIS + ST StdPeriph (unchanged) |

## Pins (BTT TFT43 V3.0-PIN.pdf)

RS232 header `RST · RX2 · TX2 · GND · +5V`, RX2 = PA3, TX2 = PA2. Encoder ENA PA8, ENB PC9,
BTN PC8 (active low, internal pull-ups). Backlight PD12. Touch CS PE6 / SCK PE5 / MISO PE4 /
MOSI PE3 / PEN PC13. LCD on FSMC bank 1, RS = A23.
