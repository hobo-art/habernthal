#ifndef myoptions_h
#define myoptions_h

/*
 * Heidelberg -> Kerala Retro Radio
 * Target Board : ESP32-S3 DevKit N16R8 (16 MB Flash, 8 MB OPI PSRAM)
 * Firmware     : ehRadio (trip5/ehRadio) or yoRadio (e2002/yoradio)
 *
 * IMPORTANT (ESP32-S3 N16R8):
 *   - Enable "OPI PSRAM" in Arduino IDE / PlatformIO!
 *   - GPIOs 35, 36, 37 are reserved for Octal PSRAM and intentionally avoided.
 *   - On the PCM5102A DAC board, wire SCK -> GND (internal clock generation).
 */

/* --- Language --- */
#define L10N_LANGUAGE       EN

/* --- Display: 0.96" SSD1306 I2C OLED (128x64) ---
 * If building WITHOUT an OLED initially, change DSP_SSD1306 to DSP_DUMMY.
 */
#define DSP_MODEL           DSP_SSD1306
#define I2C_SDA             8
#define I2C_SCL             9
#define I2C_RST             -1
#define DSP_INVERT_TITLE    true

/* --- Audio: PCM5102A I2S Stereo DAC (3.5 mm AUX out -> Boombox AUX-IN) --- */
#define I2S_DOUT            4       /* PCM5102A DIN  */
#define I2S_BCLK            5       /* PCM5102A BCK  */
#define I2S_LRC             6       /* PCM5102A LCK  */

/* --- Physical Tuning Knob: KY-040 Rotary Encoder --- */
#define ENC_BTNL            10      /* KY-040 CLK    */
#define ENC_BTNR            11      /* KY-040 DT     */
#define ENC_BTNB            12      /* KY-040 SW     */
#define ENC_INTERNALPULLUP  true
#define ENC_HALFQUARD       false   /* Set to true if each detent skips 2 stations */

#endif
