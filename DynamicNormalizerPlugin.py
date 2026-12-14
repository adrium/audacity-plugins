"""Dynamic Normalizer: Python version of DynamicNormalizer.ny.

Assumes `pyquist` binds the Nyquist functions one-to-one (snd-avg -> snd_avg,
db-to-linear -> db_to_linear, ...) and exposes Audacity's globals:
s (the selection: one sound, or a list of two for stereo), len (its length
in samples) and SOUND_SRATE (*sound-srate*).
Names match the .ny file, so the two can be read side by side.
"""

import math
import pyquist

# Controls (set by Audacity's dialog)
controlFrameLen = 500.0  # ms
controlSmooth = 20       # frames on each side of the centre frame, 0 .. 50 (0 = no smoothing)
controlPeak = -0.5       # dB
controlMaxGain = 20.0    # dB


def getDetectorSignal(paramSig):
	"""Signal for peak detection. Stereo is linked: the louder channel at each sample."""
	if isinstance(paramSig, list):
		return pyquist.s_max(pyquist.s_abs(paramSig[0]), pyquist.s_abs(paramSig[1]))
	return paramSig  # OP_PEAK already ignores the sign


def getFrameGains(paramSig, paramT0, paramSR, paramFrameSamps, paramNumFrames, paramTargetDb, paramMaxGainDb):
	"""Gain (dB) each frame needs for its peak to hit the target, capped at max gain."""
	# Silence appended up to a whole number of frames: snd_avg only measures a
	# last partial frame if it is at least half a frame long.
	varPadded = pyquist.snd_add(getDetectorSignal(paramSig),
		pyquist.snd_const(0.0, paramT0, paramSR, paramNumFrames * paramFrameSamps / paramSR))
	# One value per frame: the peak of that frame's samples
	varPeakSnd = pyquist.snd_avg(varPadded, paramFrameSamps, paramFrameSamps, pyquist.OP_PEAK)
	varGains = []
	for varI in range(paramNumFrames):
		varPeak = pyquist.snd_fetch(varPeakSnd) or 0.0  # None once the sound has ended
		if varPeak > 1.0e-9:
			varGains.append(min(paramMaxGainDb, paramTargetDb - pyquist.linear_to_db(varPeak)))
		else:
			varGains.append(paramMaxGainDb)  # silent frame
	return varGains


def windowFilter(paramIn, paramNum, paramHalf, paramMode):
	"""Sliding window over +/- paramHalf frames:
	'min'      = smallest value,
	'binomial' = weighted average with binomial weights C(n, k), n = 2 * paramHalf
	             (a close approximation of a Gaussian, exactly 0 beyond the window).
	Near the edges the window shrinks to the frames that exist, and the
	weighted sum is divided by the weights actually used."""
	# Binomial weights from each previous one: w[k+1] = w[k] * (n - k) / (k + 1)
	varN = 2 * paramHalf
	varWeights = [1.0]
	for varK in range(varN):
		varWeights.append(varWeights[varK] * (varN - varK) / (varK + 1))

	varOut = []
	for varI in range(paramNum):
		varLo = max(0, varI - paramHalf)
		varHi = min(paramNum - 1, varI + paramHalf)
		if paramMode == 'min':
			varOut.append(min(paramIn[varLo:varHi + 1]))
		elif paramMode == 'binomial':
			varSum = 0.0
			varWeightSum = 0.0
			for varJ in range(varLo, varHi + 1):
				varWeight = varWeights[varJ - varI + paramHalf]
				varSum += varWeight * paramIn[varJ]
				varWeightSum += varWeight
			varOut.append(varSum / varWeightSum)
		else:
			raise ValueError("windowFilter: paramMode must be 'min' or 'binomial', not %r" % (paramMode,))
	return varOut


def makeGainEnv(paramGainsDb, paramNum, paramFrameSamps, paramLen, paramT0, paramSR):
	"""Gain envelope at audio rate: a breakpoint at the centre of each frame,
	straight lines in between. Times are sample counts relative to paramT0."""
	varList = [0, pyquist.db_to_linear(paramGainsDb[0])]  # hold the first gain from the start
	for varI in range(paramNum):
		varStart = varI * paramFrameSamps
		varEnd = min(paramLen, varStart + paramFrameSamps)
		varList += [(varStart + varEnd) // 2, pyquist.db_to_linear(paramGainsDb[varI])]
	varList += [paramLen, pyquist.db_to_linear(paramGainsDb[paramNum - 1])]  # hold the last gain to the end
	varList += [paramLen + 1]  # snd-pwl lists end with a time (value 0 after it)
	return pyquist.snd_pwl(paramT0, paramSR, varList)


def peakLevel(paramSig):
	varLen = int(pyquist.len)
	varSR = pyquist.SOUND_SRATE
	varT0 = pyquist.snd_t0(paramSig[0] if isinstance(paramSig, list) else paramSig)
	varFrameSamps = max(1, round(controlFrameLen * 0.001 * varSR))
	varNumFrames = -(-varLen // varFrameSamps)  # ceiling division
	varHalf = controlSmooth
	if varLen < 2:
		return paramSig

	varGains = getFrameGains(paramSig, varT0, varSR, varFrameSamps, varNumFrames, controlPeak, controlMaxGain)
	# The min filter is one frame wider than the average, so the smoothed gain
	# never exceeds what this frame or its neighbours allow (no overshoot).
	varGains = windowFilter(varGains, varNumFrames, varHalf + 1, 'min')
	varGains = windowFilter(varGains, varNumFrames, varHalf, 'binomial')
	# mult with a stereo list multiplies each channel by the same envelope
	return pyquist.mult(paramSig, makeGainEnv(varGains, varNumFrames, varFrameSamps, varLen, varT0, varSR))


result = peakLevel(pyquist.s)  # Audacity replaces the selection with this
