"""Peak Compressor: Python version of PeakCompressor.ny.

Assumes `pyquist` binds the Nyquist functions one-to-one (snd-avg -> snd_avg,
snd-follow -> snd_follow, ...) and exposes Audacity's globals:
s (the selection: one sound, or a list of two for stereo), len (its length
in samples) and SOUND_SRATE (*sound-srate*).
Names match the .ny file, so the two can be read side by side.

Every snd_* function works on whole sounds (sample streams), not single
numbers: snd_scale(k, x) multiplies every sample by k, snd_prod(a, b)
multiplies two sounds sample by sample, and so on.
"""

import math
import pyquist

# Controls (set by Audacity's dialog)
controlThreshold = -12.0  # dB
controlRatio = 4.0        # :1
controlKnee = 6.0         # dB
controlAttack = 10.0      # ms (lookahead)
controlRelease = 200.0    # ms

# Lowest gain reduction (dB) the release stage works with; inaudible.
varFloorDb = 0.001


def getDetectorSignal(paramSig):
	"""Signal for peak detection. Stereo is linked: the louder channel at each sample."""
	if isinstance(paramSig, list):
		return pyquist.s_max(pyquist.s_abs(paramSig[0]), pyquist.s_abs(paramSig[1]))
	return paramSig  # OP_PEAK already ignores the sign


def getBlockPeaks(paramSig, paramT0, paramSR, paramDur, paramStep):
	"""Peak of each block of paramStep samples (every sample is in exactly one block).
	Silence is appended so the last, partial block is measured too.
	Result: a sound at the block rate, SR / paramStep."""
	varPadded = pyquist.snd_add(getDetectorSignal(paramSig), pyquist.snd_const(0.0, paramT0, paramSR, paramDur))
	return pyquist.snd_avg(varPadded, paramStep, paramStep, pyquist.OP_PEAK)


def getReductionDb(paramPeaks, paramThresholdDb, paramRatio, paramKneeDb, paramDur):
	"""Gain reduction (dB) each block needs, with a soft knee:
	    (1 - 1/ratio) * over^2 / (over + knee)
	where over = peak dB above the threshold (0 below it)."""
	varThresholdLin = pyquist.db_to_linear(paramThresholdDb)
	varThresholdSnd = pyquist.snd_const(varThresholdLin, pyquist.snd_t0(paramPeaks), pyquist.snd_srate(paramPeaks), paramDur)
	# over = 20/ln(10) * (ln(max(peak, threshold)) - ln(threshold))
	varOver = pyquist.snd_scale(20.0 / math.log(10.0),
		pyquist.snd_offset(pyquist.snd_log(pyquist.snd_maxv(paramPeaks, varThresholdSnd)), -math.log(varThresholdLin)))
	# over * over * 1 / (over + knee); the tiny minimum only avoids 0/0
	varSoft = pyquist.snd_prod(pyquist.snd_prod(varOver, varOver),
		pyquist.snd_recip(pyquist.snd_offset(varOver, max(paramKneeDb, 0.0001))))
	return pyquist.snd_scale(1.0 - 1.0 / paramRatio, varSoft)


def applyEnvelope(paramReduction, paramT0, paramAttackBlocks, paramReleaseSec, paramDur):
	"""Attack and release of the gain reduction. With r = reduction per block
	and W = paramAttackBlocks:

	Attack (lookahead), two snd_avg passes:
	    held[k] = max(r[k-W .. k])           (hold each peak's reduction for W blocks)
	    att[k]  = mean(held[k .. k+W-1])     (ramp in over W blocks, ahead of the peak)
	The reduction is complete when the peak arrives, and never below what a
	block or the block before it needs. snd_avg windows look forward
	(k .. k+size-1), so the input is delayed by W blocks with zeros in front.

	Release, one snd_follow pass (rise time 0, no lookahead):
	    out[k] = max(att[k], out[k-1] * fallFactor, floor)
	Rises pass through at once; falls are limited to 90% per release time.
	snd_follow falls from 1 to the floor in its fall time; with floor
	0.001 = 0.1**3 that is 3 times as long as a 90% fall, hence 3 * release."""
	varRate = pyquist.snd_srate(paramReduction)
	varShifted = pyquist.snd_xform(paramReduction, varRate, paramT0 + paramAttackBlocks / varRate,
		pyquist.MIN_START_TIME, pyquist.MAX_STOP_TIME, 1.0)
	varPadded = pyquist.snd_add(varShifted, pyquist.snd_const(0.0, paramT0, varRate, paramDur))
	varHeld = pyquist.snd_avg(varPadded, paramAttackBlocks + 1, 1, pyquist.OP_PEAK)
	varAttack = pyquist.snd_avg(varHeld, paramAttackBlocks, 1, pyquist.OP_AVERAGE)
	varFallTime = max(0.0, 3.0 * paramReleaseSec - 0.5 / varRate)
	return pyquist.snd_follow(varAttack, varFloorDb, 0.0, varFallTime, 0)


def reductionToGain(paramReductionDb):
	"""Gain reduction (dB) to linear gain: 10 ** (-dB / 20)."""
	return pyquist.snd_exp(pyquist.snd_scale(math.log(10.0) / -20.0, paramReductionDb))


def compressSignal(paramSig):
	varLen = int(pyquist.len)
	varSR = pyquist.SOUND_SRATE
	varT0 = pyquist.snd_t0(paramSig[0] if isinstance(paramSig, list) else paramSig)
	varAttackSamps = controlAttack * 0.001 * varSR
	# blocks of at most 1 ms, and at least 4 blocks per attack
	varStep = max(1, min(round(0.001 * varSR), round(varAttackSamps / 4.0)))
	varAttackBlocks = max(1, round(varAttackSamps / varStep))
	# length of the zero padding, with room for the lookahead and the last block
	varDur = (varLen + varStep * (2 * varAttackBlocks + 2)) / varSR

	varReduction = getBlockPeaks(paramSig, varT0, varSR, varDur, varStep)
	varReduction = getReductionDb(varReduction, controlThreshold, controlRatio, controlKnee, varDur)
	varReduction = applyEnvelope(varReduction, varT0, varAttackBlocks, controlRelease * 0.001, varDur)
	# snd_up interpolates linearly between blocks, back to the audio rate;
	# mult with a stereo list multiplies each channel by the same gain
	return pyquist.mult(paramSig, pyquist.snd_up(varSR, reductionToGain(varReduction)))


result = compressSignal(pyquist.s)  # Audacity replaces the selection with this
