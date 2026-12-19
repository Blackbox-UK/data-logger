# Flash the BTT TFT43 V3.0 front panel

File: **`BIGTREE_TFT43_V3.0.envlogger-<version>.bin`** from the GitHub Actions artifact of the
matching release (or `make` in `tft43-firmware/`). The version must equal the logger's
`VERSION`; the SYSTEM screen shows both. Time: about 5 minutes. You need a microSD card
(32 GB or smaller).

## 1. Prepare the card

1. Format the microSD card as **FAT32**.
2. Copy the `.bin` to the **root** of the card (not in a folder). **Don't rename it**: the
   panel's bootloader only takes files that start with `BIGTREE_TFT43_V3.0` and end in `.bin`.
3. Nothing else is needed on the card (no `TFT43` folder, no `config.ini`).

## 2. Flash

1. With the panel **unpowered**, push the card into its microSD slot.
2. Power the panel (from the logger's 5 V, or any 5 V supply). D6 red = power, D4 red = card seen.
3. A progress bar shows for about 10 seconds, then the firmware starts with an **envlogger**
   splash. If nothing happens, power off, push the card out and back in firmly, and power on
   again — the bootloader sometimes misses the card on the first try.
4. Optional check: back in the PC the file is now `...bin.CUR`, which means it was flashed.
5. Take the card out; it isn't needed to run.

## 3. First start

- **Touch calibration:** a panel calibrated under BTT or the CNC firmware keeps its calibration.
  Otherwise tap the three crosses. To redo it any time, hold a finger on the screen during the
  splash, or SYSTEM → *calibrate touch*.
- **Link:** with the logger running and the USB-TTL cable connected (TXD→RX2, RXD→TX2, GND→GND;
  the cable's red 5 V wire unconnected), the panel shows HOME within 2 s. **NO LINK TO LOGGER**
  means check the cable, then swap the two data wires; the web *Faults* page shows E55 while
  the Pi cannot hear the panel.
- **Version:** SYSTEM shows `logger vX.Y.Z` and `panel fw vX.Y.Z`; they should match, and
  `proto 1 ►` confirms the protocol version agrees.

## Going back to stock

Copy BTT's `BIGTREE_TFT43_V3.0.28.x.bin`, its `TFT43` folder and `config.ini` (from
BIGTREETECH-TouchScreenFirmware, "Copy to SD Card root directory to update") to a FAT32 card and
repeat step 2.
