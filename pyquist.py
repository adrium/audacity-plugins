"""pyquist: a small NumPy copy of the Nyquist functions used by
DynamicNormalizerPlugin.py and PeakCompressorPlugin.py, for testing them outside Audacity.

Behaviour follows the Nyquist C source shipped with Audacity 3.4.2
(lib-src/libnyquist), including these details:
- samples are stored as 32-bit floats, as in Nyquist;
- snd_avg emits round(len / step) values; windows that run past the end
  are filled with zeros (a last partial block shorter than half a step
  is therefore never measured);
- snd_follow is a line-by-line port of its sample loop, delay buffer included;
- snd_up interpolates linearly between input samples;
- sounds with different start times are aligned by time, as Nyquist does.
It is an emulation, not Nyquist: lazy evaluation, logical stop times and
error checks are left out.

A sound is a Sound object; a stereo selection is a list of two Sounds.
Set the selection with setSelection() before running a plugin.
"""

import math
import numpy as np

OP_AVERAGE = 'average'
OP_PEAK = 'peak'
MIN_START_TIME = -1.0e20
MAX_STOP_TIME = 1.0e20

# Audacity's globals, set by setSelection()
s = None
len = 0
SOUND_SRATE = 44100.0


class Sound:
	"""Samples (32-bit floats), sample rate and start time (t0, in seconds)."""

	def __init__(self, paramSamples, paramSrate, paramT0=0.0):
		self.samples = np.asarray(paramSamples, dtype=np.float32)
		self.srate = float(paramSrate)
		self.t0 = float(paramT0)
		self.fetchPos = 0  # read position for snd_fetch

	def __len__(self):
		return self.samples.size


def setSelection(paramSig, paramSrate=None):
	"""Make paramSig (a Sound or a list of two Sounds) the selection, as Audacity would."""
	global s, len, SOUND_SRATE
	varFirst = paramSig[0] if isinstance(paramSig, list) else paramSig
	s = paramSig
	len = varFirst.samples.size
	SOUND_SRATE = paramSrate if paramSrate is not None else varFirst.srate


# ---------------------------------------------------------------- helpers

def _startIndex(paramSound, paramT0):
	"""Sample offset of paramSound's start relative to time paramT0."""
	return int(round((paramSound.t0 - paramT0) * paramSound.srate))


def _aligned(paramA, paramB, paramUnion):
	"""Both sounds' samples on a common time grid (zeros outside a sound).
	paramUnion True: cover both sounds (as snd-add); False: only where both exist."""
	if paramA.srate != paramB.srate:
		raise ValueError('sample rates differ: %g and %g' % (paramA.srate, paramB.srate))
	varT0 = min(paramA.t0, paramB.t0)
	varOffA = _startIndex(paramA, varT0)
	varOffB = _startIndex(paramB, varT0)
	varEndA = varOffA + paramA.samples.size
	varEndB = varOffB + paramB.samples.size
	varEnd = max(varEndA, varEndB) if paramUnion else min(varEndA, varEndB)
	varX = np.zeros(max(varEnd, 0), dtype=np.float64)
	varY = np.zeros(max(varEnd, 0), dtype=np.float64)
	varX[varOffA:min(varEndA, varEnd)] = paramA.samples[:max(0, min(varEndA, varEnd) - varOffA)]
	varY[varOffB:min(varEndB, varEnd)] = paramB.samples[:max(0, min(varEndB, varEnd) - varOffB)]
	return varX, varY, varT0, paramA.srate


def _map(paramSound, paramFn):
	return Sound(paramFn(paramSound.samples.astype(np.float64)), paramSound.srate, paramSound.t0)


# ---------------------------------------------------------------- snd-* primitives

def snd_t0(paramSound):
	return paramSound.t0


def snd_srate(paramSound):
	return paramSound.srate


def snd_const(paramValue, paramT0, paramSrate, paramDur):
	return Sound(np.full(int(round(paramDur * paramSrate)), paramValue), paramSrate, paramT0)


def snd_scale(paramFactor, paramSound):
	return _map(paramSound, lambda x: paramFactor * x)


def snd_offset(paramSound, paramOffset):
	return _map(paramSound, lambda x: x + paramOffset)


def snd_log(paramSound):
	with np.errstate(divide='ignore', invalid='ignore'):
		return _map(paramSound, np.log)


def snd_exp(paramSound):
	return _map(paramSound, np.exp)


def snd_recip(paramSound):
	with np.errstate(divide='ignore'):
		return _map(paramSound, lambda x: 1.0 / x)


def snd_add(paramA, paramB):
	"""Sum; starts at the earlier start, ends at the later end."""
	varX, varY, varT0, varSr = _aligned(paramA, paramB, True)
	return Sound(varX + varY, varSr, varT0)


def snd_prod(paramA, paramB):
	"""Product; ends when either sound ends."""
	varX, varY, varT0, varSr = _aligned(paramA, paramB, False)
	return Sound(varX * varY, varSr, varT0)


def snd_maxv(paramA, paramB):
	"""Larger of two sounds per sample; ends when either sound ends."""
	varX, varY, varT0, varSr = _aligned(paramA, paramB, False)
	return Sound(np.maximum(varX, varY), varSr, varT0)


def snd_minv(paramA, paramB):
	"""Defined in nyquist.lsp as -max(-a, -b)."""
	return snd_scale(-1.0, snd_maxv(snd_scale(-1.0, paramA), snd_scale(-1.0, paramB)))


def snd_xform(paramSound, paramSrate, paramTime, paramStart, paramStop, paramScale):
	"""Copy with a new start time and scale (start/stop clipping not emulated)."""
	if paramSrate != paramSound.srate:
		raise NotImplementedError('snd_xform: changing the sample rate is not emulated')
	if paramStart > MIN_START_TIME or paramStop < MAX_STOP_TIME:
		raise NotImplementedError('snd_xform: start/stop clipping is not emulated')
	return Sound(paramSound.samples.astype(np.float64) * paramScale, paramSound.srate, paramTime)


def snd_avg(paramSound, paramBlockSize, paramStepSize, paramOp):
	"""Output k = op(input[k*step .. k*step+blocksize-1]), zeros past the end.
	Emits round(len / step) values, at rate srate / step, same start time."""
	varIn = paramSound.samples.astype(np.float64)
	varCount = int(math.floor(varIn.size / paramStepSize + 0.5))
	varNeed = (varCount - 1) * paramStepSize + paramBlockSize if varCount > 0 else 0
	varPadded = np.zeros(max(varNeed, varIn.size))
	varPadded[:varIn.size] = varIn
	varOut = np.empty(varCount)
	for varK in range(varCount):
		varBlock = varPadded[varK * paramStepSize:varK * paramStepSize + paramBlockSize]
		if paramOp == OP_PEAK:
			varOut[varK] = np.abs(varBlock).max()
		elif paramOp == OP_AVERAGE:
			varOut[varK] = varBlock.sum() / paramBlockSize
		else:
			raise ValueError('snd_avg: unknown operation %r' % (paramOp,))
	return Sound(varOut, paramSound.srate / paramStepSize, paramSound.t0)


def snd_fetch(paramSound):
	"""Next sample as a float, or None once the sound has ended."""
	if paramSound.fetchPos >= paramSound.samples.size:
		return None
	varValue = float(paramSound.samples[paramSound.fetchPos])
	paramSound.fetchPos += 1
	return varValue


def snd_pwl(paramT0, paramSrate, paramList):
	"""Piecewise linear: paramList = [t1, v1, t2, v2, ..., tEnd], times in samples.
	Starts at value 0 at sample 0 and ends (value 0) at tEnd."""
	varTimes = [0.0] + [float(x) for x in paramList[0:-1:2]] + [float(paramList[-1])]
	varValues = [0.0] + [float(x) for x in paramList[1::2]] + [0.0]
	if varTimes[1] == 0.0:  # a breakpoint at sample 0 replaces the implicit start
		varTimes, varValues = varTimes[1:], varValues[1:]
	if any(b < a for a, b in zip(varTimes, varTimes[1:])):
		raise ValueError('snd_pwl: breakpoint times must not decrease')
	varN = int(paramList[-1])
	return Sound(np.interp(np.arange(varN), varTimes, varValues), paramSrate, paramT0)


def snd_follow(paramSound, paramFloor, paramRiseTime, paramFallTime, paramLookahead):
	"""Port of follow.c: envelope follower with a delay buffer of lookahead + 1."""
	varSr = paramSound.srate
	varLook = paramLookahead + 1
	varBuf = np.full(varLook, paramFloor, dtype=np.float32)
	varDelay = 0
	varPrev = varLook - 1
	varLogFloor = math.log(paramFloor)
	varRise = math.exp(-varLogFloor / (varSr * paramRiseTime + 0.5))
	varFall = math.exp(varLogFloor / (varSr * paramFallTime + 0.5))
	varOut = np.empty(paramSound.samples.size, dtype=np.float32)
	for varI, varCurrent in enumerate(paramSound.samples):
		varCurrent = np.float32(varCurrent)
		varHigh = np.float32(varBuf[varPrev] * varRise)
		varLow = np.float32(varBuf[varPrev] * varFall)
		if varLow < paramFloor:
			varLow = np.float32(paramFloor)
		if varCurrent < varLow:
			varBuf[varDelay] = varLow
		elif varCurrent < varHigh:
			varBuf[varDelay] = varCurrent
		else:
			# work back from current
			varRiseInv = 1.0 / varRise
			varTemp = varCurrent * varRiseInv
			varOk = False
			varPtr = varPrev
			for _ in range(varLook - 2):
				if varBuf[varPtr] < varTemp:
					varBuf[varPtr] = varTemp
					varTemp *= varRiseInv
					varPtr = (varPtr - 1) % varLook
				else:
					varOk = True
					break
			if not varOk and varBuf[varPtr] < varTemp:
				varTemp = float(varBuf[varPtr])
				for _ in range(varLook - 1):
					varPtr = (varPtr + 1) % varLook
					varTemp *= varRise
					varBuf[varPtr] = varTemp
			else:
				varBuf[varDelay] = varCurrent
		varPrev = varDelay
		varDelay = (varDelay + 1) % varLook
		varOut[varI] = varBuf[varDelay]
	return Sound(varOut, varSr, paramSound.t0)


def snd_up(paramSrate, paramSound):
	"""Raise the sample rate by linear interpolation between input samples."""
	varIn = paramSound.samples.astype(np.float64)
	varRatio = paramSrate / paramSound.srate
	varN = int(math.floor(varIn.size * varRatio + 0.5))
	varPos = np.arange(varN) / varRatio
	varPadded = np.append(varIn, 0.0)  # after the last sample the input reads zeros
	return Sound(np.interp(varPos, np.arange(varPadded.size), varPadded), paramSrate, paramSound.t0)


# ---------------------------------------------------------------- high-level functions

def s_abs(paramSound):
	return _map(paramSound, np.abs)


def s_max(paramA, paramB):
	return snd_maxv(paramA, paramB)


def mult(paramA, paramB):
	"""Product of sounds or numbers; a list (stereo) is multiplied channel by channel."""
	if isinstance(paramA, list):
		return [mult(varCh, paramB) for varCh in paramA]
	if isinstance(paramB, list):
		return [mult(paramA, varCh) for varCh in paramB]
	if isinstance(paramA, (int, float)):
		return snd_scale(paramA, paramB)
	if isinstance(paramB, (int, float)):
		return snd_scale(paramB, paramA)
	return snd_prod(paramA, paramB)


def db_to_linear(paramDb):
	return math.exp(paramDb * math.log(10.0) / 20.0)


def linear_to_db(paramLinear):
	return 20.0 * math.log(paramLinear) / math.log(10.0)
