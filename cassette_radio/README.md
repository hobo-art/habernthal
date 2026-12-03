# Retro Cassette Player for Kerala FM (€100 DIY Build)

Home DIY project inside **Habernthal** (`Wohnung 4`, Heidelberg): turn a retro Amazon.de radio/cassette (or CD/cassette) boombox into a standalone **24×7 Wi-Fi radio** on `IchWill` tuned to **Kerala FM, Malayalam diaspora, global community, and Heidelberg/German** stations — with **no spare phone needed**.

---

## 1. Architecture (Why ESP32-S3 instead of Raspberry Pi)

In Germany right now, a Raspberry Pi Zero 2 W is out of stock at MSRP at BerryBase/Reichelt/Welectron and costs €40–€60 on Amazon Marketplace alone, which busts a €100 total budget once you buy the boombox.

An **ESP32-S3 N16R8** (16 MB Flash + 8 MB OPI PSRAM) paired with a **PCM5102A I2S Stereo DAC** plugged into the boombox's **3.5 mm AUX-IN** and running **[ehRadio](https://github.com/trip5/ehRadio)** (or **[yoRadio](https://github.com/e2002/yoradio)**) solves this cleanly:
- **~€28–€36** for all streaming electronics (in stock on Amazon.de).
- **2.4 GHz Wi-Fi** connects directly to `IchWill` (`2447 MHz`, Ch 8).
- **2-second boot time** & **<0.5 W idle power** for 24×7 operation.
- **No SD card to corrupt** when you switch the wall socket off.
- **Zero phone tethering:** standalone physical tuning knob (`KY-040`) + optional 0.96" OLED readout, plus a built-in local web UI (`http://<device-ip>`) to manage presets from any browser.
- **Future Habernthal hook:** `ehRadio` / `yoRadio` exposes a simple HTTP/MQTT control API, so we can later wire station switching or mute straight into **Sub-Etha Wrist Hub** (`wrist-hub.service`).

---

## 2. €100 Shopping List (Amazon.de)

### A. Retro Player with 3.5 mm AUX-IN (~€45–€55)
Pick **one** (double-check that the product listing explicitly says **AUX-IN**, not just `Kopfhöreranschluss` / headphone-out):
- **Pure 70s/80s Retro Radio + Cassette:** **Muse M-152 RC / M-152 WS** (~€40–€54) — vintage carry handle, analog tuning scale, cassette deck, **3.5 mm AUX-IN**.
- **CD + Cassette + Radio + AUX-IN:** **Reflexion RCR2260** (~€50), **Medion E66476 / MD44176** (~€49), **Metronic 477131** (~€47–€53), or **Karcher RR 5042 / RR 5045** (~€45).
- *(Avoid models like the Soundmaster RR20SI unless you verify AUX-IN — many listings only include a 3.5 mm headphone output.)*

### B. Dedicated Wi-Fi Tuner Electronics (~€28–€36)

| Part | Amazon.de Search Term | Est. Price |
| :--- | :--- | :---: |
| **ESP32-S3 N16R8 Dev Board** *(8 MB PSRAM required for HLS)* | `ESP32-S3 N16R8 DevKit Dual USB-C` | €10–€13 |
| **PCM5102A I2S Stereo DAC** *(with 3.5 mm jack)* | `PCM5102A I2S DAC Decoder Modul 3.5mm` | €6–€9 |
| **KY-040 Rotary Encoder** *(physical station knob + push)* | `KY-040 Drehgeber Rotary Encoder` | €3–€5 |
| **0.96" I2C OLED (SSD1306)** *(optional station readout)* | `0.96 Zoll OLED SSD1306 I2C` | €5–€7 |
| **Jumper Wires + 3.5 mm AUX Cable** | `Dupont Jumper Kabel Female-Female` + `3.5mm Klinke Kabel` | €5–€7 |
| **5V USB-C Power Supply** | Reuse any spare phone charger | €0 |
| **Optional (only if you hear mains hum)** | `3.5mm Entstörfilter Ground Loop Isolator` | (€7) |

**Estimated Total:** **€73 – €91** (comfortably under €100, even with an optional €7 ground-loop isolator).

---

## 3. Workspace Contents

| Path | Purpose |
| :--- | :--- |
| `manual/index.html` | Interactive LEGO/IKEA living assembly canvas (draggable hardware objects, live `myoptions.h`, skip/ASAP reconfiguration, stealth 6×C bay & Smart Cassette guides) |
| `firmware/myoptions.h` | Drop-in pin configuration for `ehRadio` / `yoRadio` on ESP32-S3 N16R8 (safe GPIOs, avoiding Octal PSRAM pins 35–37) |
| `scripts/build_playlists.py` | Zero-dependency Python 3 script to query Radio Browser live, health-check streams, and regenerate both playlists |
| `playlists/kerala_global.m3u` | **49 live-verified stations** ready to audition today in VLC or `mpv` |
| `playlists/playlist.csv` | **48 ESP32-S3-ready stations** in `ehRadio` / `yoRadio` 3-column tab-separated format (`Name\tURL\t0`) ready for web UI upload |

### Included Station Mix (40 Verified Live)
- **24 Direct Kerala / Malayalam MP3 & AAC streams** (most reliable on ESP32-S3): *Radio Digital Malayali, Ahalia FM, Radio Keral, Radio Onattukara, Radio Palakkad, Radio Suno 87.6 FM, London Malayalam Radio, 986 FM Malayalam, Kaathoram Live, Kancheeravam Radio, Aural Radio Kerala*, and more.
- **6 Akashvani / AIR Kerala HLS (`.m3u8`) streams**: *Aakashvani Kochi Main, Aakashvani Kannur, Akashvani Devikulam, Ananthapuri FM, AIR Malayalam, Radio Kochi*.
- **10 Global Community & Heidelberg/German streams**: *Radio Paradise (Main & Mellow), SomaFM (Groove Salad & Lush), FIP France, Radio Swiss Jazz, KEXP Seattle, SWR3, SWR1 BW, Deutschlandfunk*.

---

## 4. Pin-by-Pin Wiring (`ESP32-S3 N16R8`)

Matches `firmware/myoptions.h` exactly. GPIOs 35–37 are intentionally avoided (used internally by Octal PSRAM on N16R8).

### PCM5102A I2S DAC → ESP32-S3
| PCM5102A Pin | ESP32-S3 Pin | Notes |
| :--- | :--- | :--- |
| `VIN` / `VCC` | `5V` | Power for onboard 3.3V regulator |
| `GND` | `GND` | Common ground |
| `SCK` | **`GND`** | **CRITICAL!** Tie `SCK` to `GND` or you will get silence |
| `DIN` | `GPIO 4` | `I2S_DOUT` |
| `BCK` | `GPIO 5` | `I2S_BCLK` |
| `LCK` | `GPIO 6` | `I2S_LRC` |

> **PCM5102A Backside Check (if silent):** Most purple/blue modules work out of the box with `SCK → GND`. If silent, verify the 4 solder jumpers on the back (`H1L`–`H4L`): `FLT=L`, `DEMP=L`, `XSMT=H` (unmute), `FMT=L` (I2S).

### 0.96" SSD1306 OLED (I2C) → ESP32-S3
| OLED Pin | ESP32-S3 Pin |
| :--- | :--- |
| `VCC` | `3V3` |
| `GND` | `GND` |
| `SDA` | `GPIO 8` |
| `SCL` | `GPIO 9` |

*(Building without an OLED first? Change `DSP_SSD1306` to `DSP_DUMMY` in `firmware/myoptions.h`.)*

### KY-040 Rotary Encoder → ESP32-S3
| KY-040 Pin | ESP32-S3 Pin |
| :--- | :--- |
| `+` | `3V3` |
| `GND` | `GND` |
| `CLK` | `GPIO 10` |
| `DT` | `GPIO 11` |
| `SW` | `GPIO 12` |

### Audio Connection
Plug a **3.5 mm stereo AUX cable** from the PCM5102A's 3.5 mm jack into the boombox's **AUX-IN** jack.

---

## 5. First Steps & Flashing

### Step 1 — Audition & Customize Streams Today (Before Parts Arrive)
```bash
# Audition the 40 verified stations right now:
mpv cassette_radio/playlists/kerala_global.m3u
# or open cassette_radio/playlists/kerala_global.m3u in VLC

# Re-probe / refresh stations from Radio Browser anytime:
python3 cassette_radio/scripts/build_playlists.py
```

### Step 2 — Flash Firmware to ESP32-S3
Recommended firmware: **[ehRadio](https://github.com/trip5/ehRadio)** (ESP32-S3-focused fork of `yoRadio` with stronger HLS `.m3u8` AAC handling for Akashvani/AIR streams):

1. Clone `https://github.com/trip5/ehRadio` (or `https://github.com/e2002/yoradio`).
2. Copy `cassette_radio/firmware/myoptions.h` into the firmware sketch root folder.
3. In **Arduino IDE** (ESP32 board package installed) or **PlatformIO**:
   - Board: `ESP32S3 Dev Module`
   - Flash Size: `16MB (128Mb)`
   - **PSRAM: `OPI PSRAM`** *(mandatory for HLS `.m3u8` streams!)*
   - Partition Scheme: `Default 4MB with spiffs` (or `16M Flash (3MB APP / 9.9MB FATFS/SPIFFS)`)
4. Upload firmware (and filesystem data if required by your chosen fork).

### Step 3 — First Boot & Playlist Upload
1. Power the ESP32-S3 via USB-C. On first boot it creates a Wi-Fi captive portal.
2. Connect once from your phone/laptop, enter `IchWill` Wi-Fi credentials, and reboot.
3. Record its DHCP IP / MAC in `DEVICES.md` (and optionally reserve a static IP on `kabelbox.local`).
4. Open `http://<device-ip>` in your browser → **Playlist** → upload `cassette_radio/playlists/playlist.csv`.
5. Switch your retro boombox to **AUX**, twist the rotary knob, and tune into Kerala.

---

## 6. Two-Stage Build Plan

- **Stage 1 (Day 1 — Zero cutting, preserves Amazon warranty):** House the ESP32-S3 + DAC + knob + OLED in a small box (or tucked behind the boombox) plugged into **AUX-IN**. Verify `IchWill` Wi-Fi stability and your favorite stations for a week.
- **Stage 2 (Stealth Retro Upgrade):** Once settled, tuck the electronics inside the boombox's **empty battery compartment** (since it runs on wall power), mount the rotary knob (and optional OLED) cleanly, and route a short 3.5 mm AUX cable to the back.

---

## Origin Thread

- Migrated from scratch thread: <t3-thread://v2/0f530df5-c77d-4301-afc6-0bffe28ba35a/6bfb007d-f39b-461d-9f85-42a34dadc964>
