# Nyquist dynamics plugins for Audacity

Two Nyquist effect plugins by Adrium, written for `;version 3` so they also run in older Audacity versions. To install one, copy the `.ny` file into Audacity's Plug-Ins folder and enable it under Effect → Plugin Manager.

| File | Purpose |
|---|---|
| `DynamicNormalizer.ny`, `DynamicNormalizerPlugin.py` | Dynamic Normalizer, and its Python version |
| `PeakCompressor.ny`, `PeakCompressorPlugin.py` | Peak Compressor, and its Python version |
| `pyquist.py`, `test_plugins.py` | Nyquist emulation and test suite |
| `tests/` | Test files and instructions for checking the plugins in Audacity |

Both plugins are built with care for sample accuracy, and both apply the same gain to the two channels of a stereo track.

## Dynamic Normalizer

Evens out loudness that drifts over time, similar in spirit to ffmpeg's `dynaudnorm`, while leaving the dynamics within each frame untouched.

- **How it works:** it brings each frame's peak to the target, with the gain capped at Max Gain. The gain changes smoothly from frame to frame.
- **No overshoot:** before smoothing, each frame takes the lowest gain needed by nearby frames, so no sample goes over the target.
- **Smoothing:** how many frames on each side the smoothing averages over; 0 means no smoothing. The weights are binomial and approximate a Gaussian. A long enough row of Pascal's triangle is chosen and its middle kept, so the bell curve fills the window to about ±3 standard deviations, as usual for Gaussian smoothing.
- **Controls:** Frame Length, Smoothing, Target Peak, Max Gain.

## Peak Compressor

Reduces the gain before each peak arrives, so no sample goes over the compression curve, not even a single-sample peak.

- **Attack:** the gain reduction ramps in over exactly the attack time and is complete when the peak arrives, at any depth. Nyquist's own envelope followers can't guarantee this.
- **Release:** an envelope follower recovers 90% of the reduction per release time. The release can't be shorter than the attack.
- **Soft knee:** a simplified soft knee, chosen for short code. It only approaches the full ratio, so a wide knee compresses loud material somewhat less.
- **Output:** there's no makeup gain, so the output is quieter.
- **Controls:** Threshold, Ratio, Knee, Attack (lookahead), Release.

## Python versions and tests

Each plugin has a Python version that follows the `.ny` file function by function.

- **Easier to read:** for the user and for the AI alike, which made the Python versions the place to work out the design. The `.ny` files are translated from them by hand.
- **pyquist:** `pyquist.py` copies the Nyquist functions the plugins use, closely following the C source that ships with Audacity.
- **Tests:** `test_plugins.py` runs the unchanged Python versions against pyquist, checking levels, the no-overshoot guarantees, timing and stereo. Run it with `python3 -m unittest -v test_plugins`.
- **In Audacity:** both `.ny` plugins were checked in Audacity 4 with the files in `tests/`, and all results matched the Python versions.

## How this was made

Built in one long conversation with Claude Opus 5.5: the user directed the design, and the AI wrote and verified the code.

- **Prompting style:** short prompts, one change at a time, with explicit constraints. They often asked for analysis or a comparison first, questioned decisions afterwards, and redirected the work when it drifted.
- **The user's knowledge:** working knowledge of audio dynamics and Nyquist, and several key ideas: binomial weights, the half-width control, and the Python versions with a Nyquist adapter. The user also made product decisions, such as accepting a ratio that is never fully reached in exchange for shorter code.
- **The AI's knowledge:** broad reference knowledge, reading the Nyquist C source, and running simulations and tests.
- **Testing in Audacity:** the AI generated test files with expected results, the user ran them in Audacity 4 and returned the exports, and the AI compared them sample by sample. A one-sample difference was traced, with Audacity's own effects as a comparison, to Audacity 4's export rather than the plugins.
- **Reliability:** where the AI reasoned without checking, it slipped several times. It was most reliable where its claims could be checked against source code or running code.
