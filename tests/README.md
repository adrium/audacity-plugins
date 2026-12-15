# Audacity test files

Six test files for checking the plugins in real Audacity, three per plugin. They are 32-bit float WAVs at 44,100 Hz, so anything over 0 dB is kept rather than clipped, and overshoots stay visible. The expected results come from running the Python versions of the plugins on these exact files.

## Setup

1. **Install the plugins:** in Audacity 4, use **Tools → Nyquist plugin installer** to add `DynamicNormalizer.ny` and `PeakCompressor.ny`, then enable both in the Plugin Manager. Restart Audacity if they don't appear under Effect.
2. **Set the project rate to 44,100 Hz** (Edit → Preferences → Audio settings), then start a new project. Otherwise the selection toolbar counts samples at the project rate, not the file's.
3. **For each test,** import the file, select exactly what's given below, and apply the plugin with the stated settings. Undo before running it again with other settings.
4. **To check results,** export as **32-bit float WAV**. 32-bit integer PCM cuts off anything over 0 dB, so an overshoot would show as a flat-topped clip instead of its real level.

## Dynamic Normalizer

**DN1_loud_last_20ms.wav: a short, loud final frame.** Select everything (Ctrl+A).
- **Settings:** Frame Length 500 ms, Smoothing 20 frames each side, Target Peak −0.5 dB, Max Gain 20 dB.
- **Expected:** the whole file peaks at **−0.5 dB**, including the loud last 20 ms. The quiet part only rises to about −37.5 dB, because with Smoothing 20 a loud frame fully lowers the gain up to 21 frames (10.5 s) away, which covers the whole file.
- **Watch for:** if the end jumps to about **+17 dB**, the last frame isn't being measured.

**DN2_stereo_level_steps.wav: target, max gain, stereo link.** Select everything. Five 6-second steps; the right channel is 6 dB quieter than the left and at a different pitch.
- **Settings:** Frame Length 500 ms, **Smoothing 2** frames each side, Target Peak −0.5 dB, Max Gain 20 dB.
- **Expected,** middle of each step:

| Step (input left) | −40 | −20 | −6 | −30 | −3 |
|---|---|---|---|---|---|
| Output left (dB) | −20 (Max Gain cap) | −0.5 | −0.5 | −10 | −0.5 |
| Output right (dB) | −26 | −6.5 | −6.5 | −16 | −6.5 |

- **Watch for:** nothing anywhere over −0.5 dB; the gain dropping about 2 s before each louder step; the right channel always 6 dB below the left.

**DN3_short_selection.wav: a short selection that doesn't start at 0.** Select only **1.000–1.200 s** in the selection toolbar. That's 200 ms, shorter than half a frame.
- **Settings:** Frame Length 500 ms, Smoothing 20 frames each side, Target Peak −0.5 dB, Max Gain 20 dB.
- **Expected:** the selection comes out at **−0.5 dB**; everything outside stays at −12 dB.
- **Watch for:** an error message, a selection much louder than −0.5 dB, or changes outside it. A small step at the selection edges is normal, since only the selection is processed.

## Peak Compressor

**PC1_single_sample_spikes.wav: catching single samples.** Select everything. A −30 dB tone with single-sample spikes at −1 dB at 0.5 s and 1.2 s.
- **Settings:** Threshold −24 dB, Ratio 4:1, Knee 0 dB, Attack 10 ms, Release 200 ms.
- **Expected:** each spike comes out at exactly **−18.25 dB**, which is also the peak of the whole file. Away from the spikes, the tone stays at −30 dB.
- **Watch for,** zoomed in on a spike: the tone already dips **before** it (about −8 dB at 5 ms before, untouched at 15 ms before) and recovers to about −1.7 dB by 200 ms after. A spike above −18.25 dB means a peak got through.

**PC2_stereo_steady_levels.wav: curve, knee and stereo link.** Select everything. Five 1.5-second steps; the right channel is 12 dB quieter.
- **Settings:** Threshold −24 dB, Ratio 4:1, Attack 10 ms, Release 200 ms; run with **Knee 0 dB**, then undo and run with **Knee 6 dB**.
- **Expected,** middle of each step, left channel (the right is always 12 dB lower):

| Input (dB) | −36 | −24 | −12 | −6 | −1 |
|---|---|---|---|---|---|
| Knee 0 dB | −36 | −24 | −21 | −19.5 | −18.25 |
| Knee 6 dB | −36 | −24 | −18 | −16.1 | −14.7 |

- **Watch for:** no change below the threshold; Knee 6 gentler, as expected from the simplified knee; the right channel getting the left's gain rather than following the curve on its own.

**PC3_edges_short_file.wav: start and end of a short file.** Select everything (0.15 s). A −6 dB tone whose very first and very last samples are spikes at −1 dB.
- **Settings:** Threshold −24 dB, Ratio 4:1, Knee 0 dB, Attack 10 ms, Release 200 ms.
- **Expected:** both edge samples at **−18.25 dB**, the tone at −19.5 dB. With Knee 6 dB: edges −14.68 dB, tone −16.13 dB.
- **Watch for:** an edge sample left louder, which would mean the lookahead fails at the start or the last block isn't measured.

## Results so far (Audacity 4)

All six tests matched the expected results: within float rounding, and bit for bit for the Dynamic Normalizer. Exports of DN1 were one sample short (265,481 instead of 265,482). Amplify and Low-Pass Filter lose the same sample, while the selection still shows all 265,482. So Audacity 4's export drops it, not the plugins. It only shows with lengths such as 6.02 s, which don't convert to a whole number of samples in floating point.
