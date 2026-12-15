"""Tests for DynamicNormalizerPlugin.py and PeakCompressorPlugin.py, run against pyquist.

Run with:  python3 -m unittest -v test_plugins
The plugin files are loaded unchanged; each test sets the selection and the
controls, then calls the plugin's main function.
"""

import importlib.util
import math
import os
import unittest

import numpy as np

import pyquist

varHere = os.path.dirname(os.path.abspath(__file__))
varSr = 44100.0


# ---------------------------------------------------------------- helpers

def loadPlugin(paramFile):
	"""Import a plugin file. Its last line runs the plugin once, so a 1-sample
	selection is set first to make that run trivial."""
	pyquist.setSelection(pyquist.Sound([0.0], varSr))
	varSpec = importlib.util.spec_from_file_location(paramFile[:-3], os.path.join(varHere, paramFile))
	varModule = importlib.util.module_from_spec(varSpec)
	varSpec.loader.exec_module(varModule)
	return varModule


def runPlugin(paramModule, paramMain, paramSig, **paramControls):
	"""Set the selection and controls, then run the plugin's main function."""
	pyquist.setSelection(paramSig)
	for varName, varValue in paramControls.items():
		if not hasattr(paramModule, varName):
			raise AttributeError('plugin has no control %s' % varName)
		setattr(paramModule, varName, varValue)
	return getattr(paramModule, paramMain)(pyquist.s)


def sound(paramSamples):
	return pyquist.Sound(paramSamples, varSr)


def tone(paramDb, paramSec, paramFreq=1000.0):
	varT = np.arange(int(paramSec * varSr)) / varSr
	return pyquist.db_to_linear(paramDb) * np.sin(2 * np.pi * paramFreq * varT)


def steppedNoise(paramRng, paramSec, paramSegSec=0.25):
	"""Noise whose level jumps between -50 and -3 dB every paramSegSec."""
	varN = int(paramSec * varSr)
	varSeg = int(paramSegSec * varSr)
	varLevels = 10 ** (paramRng.uniform(-50, -3, varN // varSeg + 1) / 20)
	return paramRng.normal(0, 0.3, varN) * np.repeat(varLevels, varSeg)[:varN]


def peakDb(paramSamples):
	return 20 * math.log10(max(np.abs(paramSamples).max(), 1e-12))


def samplesOf(paramSig):
	if isinstance(paramSig, list):
		return [varCh.samples.astype(np.float64) for varCh in paramSig]
	return paramSig.samples.astype(np.float64)


def staticCurveDb(paramLevelDb, paramThreshold, paramRatio, paramKnee):
	"""The compressor's static curve: output level (dB) for an input level (dB)."""
	varOver = np.maximum(0.0, paramLevelDb - paramThreshold)
	return paramLevelDb - (1 - 1 / paramRatio) * varOver ** 2 / (varOver + max(paramKnee, 0.0001))


# ---------------------------------------------------------------- pyquist itself

class TestPyquist(unittest.TestCase):

	def test_avg_counts_and_zero_padding(self):
		varX = pyquist.Sound(np.arange(10.0), 10)
		np.testing.assert_array_equal(pyquist.snd_avg(varX, 4, 4, pyquist.OP_PEAK).samples, [3, 7, 9])
		# round(10 / 3) = 3 values: the last sample (9) is never measured
		np.testing.assert_array_equal(pyquist.snd_avg(varX, 3, 3, pyquist.OP_PEAK).samples, [2, 5, 8])

	def test_pwl_breakpoints_in_samples(self):
		varEnv = pyquist.snd_pwl(0.0, 10, [0, 1.0, 4, 3.0, 8])
		np.testing.assert_allclose(varEnv.samples, [1, 1.5, 2, 2.5, 3, 2.25, 1.5, 0.75])

	def test_up_is_linear(self):
		varUp = pyquist.snd_up(40, pyquist.Sound([0.0, 1.0, 0.0], 10))
		np.testing.assert_allclose(varUp.samples[:9], [0, .25, .5, .75, 1, .75, .5, .25, 0])

	def test_follow_without_lookahead(self):
		# rises pass through; falls by the fall factor per sample, never below the floor
		varOut = pyquist.snd_follow(pyquist.Sound([0, 5, 0, 0], 100), 0.001, 0.0, 0.01, 0).samples
		np.testing.assert_allclose(varOut, [0.001, 5, 0.05, 0.001], rtol=1e-5)


# ---------------------------------------------------------------- Dynamic Normalizer

class TestDynamicNormalizer(unittest.TestCase):

	@classmethod
	def setUpClass(cls):
		cls.plugin = loadPlugin('DynamicNormalizerPlugin.py')

	def run_(self, paramSig, **paramControls):
		varDefaults = dict(controlFrameLen=500.0, controlSmooth=20, controlPeak=-0.5, controlMaxGain=20.0)
		varDefaults.update(paramControls)
		return runPlugin(self.plugin, 'peakLevel', paramSig, **varDefaults)

	def test_length_preserved(self):
		varX = tone(-20, 3.3)
		self.assertEqual(len(self.run_(sound(varX))), varX.size)
		varOut = self.run_([sound(varX), sound(varX)])
		self.assertEqual([len(varCh) for varCh in varOut], [varX.size, varX.size])

	def test_steady_tone_reaches_target(self):
		varOut = samplesOf(self.run_(sound(tone(-20, 10))))
		varMiddle = varOut[int(3 * varSr):int(7 * varSr)]
		self.assertAlmostEqual(peakDb(varMiddle), -0.5, delta=0.05)

	def test_max_gain_caps_quiet_audio(self):
		varOut = samplesOf(self.run_(sound(tone(-60, 10))))
		varMiddle = varOut[int(3 * varSr):int(7 * varSr)]
		self.assertAlmostEqual(peakDb(varMiddle), -40.0, delta=0.05)

	def _assertNeverAboveTarget(self, paramSeconds):
		varRng = np.random.default_rng(1)
		for varSmooth in (0, 3, 20):
			for varFrameLen in (100.0, 500.0):
				varX = steppedNoise(varRng, paramSeconds)
				varOut = samplesOf(self.run_(sound(varX), controlSmooth=varSmooth, controlFrameLen=varFrameLen))
				with self.subTest(smooth=varSmooth, frameLen=varFrameLen):
					self.assertLessEqual(peakDb(varOut), -0.5 + 0.001)

	def test_never_above_target_whole_frames(self):
		# 6 s: a whole number of 100 ms and 500 ms frames
		self._assertNeverAboveTarget(6.0)

	def test_loud_last_frame_measured(self):
		"""A last partial frame of 300 ms (over half a frame) is measured."""
		varX = np.concatenate([tone(-40, 6.0), tone(-3, 0.3)])
		self.assertLessEqual(peakDb(samplesOf(self.run_(sound(varX)))), -0.5 + 0.001)

	def test_loud_short_last_frame(self):
		"""snd-avg emits round(len / frame) peaks, so without padding a last
		partial frame shorter than half a frame is never measured. Here the last
		20 ms are loud; unmeasured, they got the quiet neighbours' +20 dB gain."""
		varX = np.concatenate([tone(-40, 6.0), tone(-3, 0.02)])
		self.assertLessEqual(peakDb(samplesOf(self.run_(sound(varX)))), -0.5 + 0.001)

	def test_stereo_is_linked(self):
		varLeft = tone(-20, 6)
		varRight = 0.25 * tone(-20, 6, 1500.0)
		varOut = samplesOf(self.run_([sound(varLeft), sound(varRight)]))
		varGainL = varOut[0][varLeft != 0] / varLeft[varLeft != 0]
		varGainR = varOut[1][varRight != 0] / varRight[varRight != 0]
		np.testing.assert_allclose(np.median(varGainL), np.median(varGainR), rtol=1e-4)
		self.assertLessEqual(max(peakDb(varOut[0]), peakDb(varOut[1])), -0.5 + 0.001)

	def test_windowFilter_binomial_weights(self):
		varImpulse = [0.0] * 9
		varImpulse[4] = 16.0
		varOut = self.plugin.windowFilter(varImpulse, 9, 2, 'binomial')
		np.testing.assert_allclose(varOut[2:7], [1, 4, 6, 4, 1])

	def test_windowFilter_truncated_binomial_weights(self):
		"""Smoothing 10 uses the middle 21 values of row 44 (m = 22) of Pascal's triangle."""
		varImpulse = [0.0] * 41
		varImpulse[20] = 1.0
		varOut = self.plugin.windowFilter(varImpulse, 41, 10, 'binomial')
		varExpected = [math.comb(44, 22 + varD) for varD in range(-10, 11)]
		np.testing.assert_allclose(varOut[10:31], np.array(varExpected) / sum(varExpected), rtol=1e-12)

	def test_windowFilter_half_zero_changes_nothing(self):
		varIn = [3.0, 1.0, 4.0, 1.0, 5.0]
		self.assertEqual(self.plugin.windowFilter(varIn, 5, 0, 'binomial'), varIn)

	def test_windowFilter_unknown_mode(self):
		with self.assertRaises(ValueError):
			self.plugin.windowFilter([1.0], 1, 1, 'mean')


# ---------------------------------------------------------------- Peak Compressor

class TestPeakCompressor(unittest.TestCase):

	@classmethod
	def setUpClass(cls):
		cls.plugin = loadPlugin('PeakCompressorPlugin.py')

	def run_(self, paramSig, **paramControls):
		varDefaults = dict(controlThreshold=-24.0, controlRatio=4.0, controlKnee=0.0,
			controlAttack=10.0, controlRelease=200.0)
		varDefaults.update(paramControls)
		return runPlugin(self.plugin, 'compressSignal', paramSig, **varDefaults)

	def test_length_preserved(self):
		varX = tone(-6, 1.3)
		self.assertEqual(len(self.run_(sound(varX))), varX.size)

	def test_below_threshold_unchanged(self):
		varX = tone(-30, 1.0)
		varOut = samplesOf(self.run_(sound(varX)))
		# only the follower's 0.001 dB floor is applied
		self.assertAlmostEqual(peakDb(varOut) - peakDb(varX), -0.001, delta=0.0005)

	def test_steady_level_matches_curve(self):
		for varKnee in (0.0, 3.0, 6.0):
			varOut = samplesOf(self.run_(sound(tone(-6, 2.0)), controlKnee=varKnee))
			varMiddle = varOut[int(0.5 * varSr):int(1.5 * varSr)]
			with self.subTest(knee=varKnee):
				self.assertAlmostEqual(peakDb(varMiddle), staticCurveDb(-6.0, -24.0, 4.0, varKnee), delta=0.01)

	def test_no_sample_above_curve(self):
		varRng = np.random.default_rng(2)
		for varAttack in (0.1, 1.0, 10.0, 100.0):
			for varKnee in (0.0, 6.0):
				varX = steppedNoise(varRng, 1.5, 0.1)
				for _ in range(5):  # single-sample spikes up to +6 dB
					varX[varRng.integers(varX.size)] = varRng.choice([-1, 1]) * varRng.uniform(0.5, 2.0)
				varThreshold = varRng.uniform(-40, -6)
				varRatio = varRng.uniform(1.5, 20)
				varOut = samplesOf(self.run_(sound(varX), controlThreshold=varThreshold,
					controlRatio=varRatio, controlKnee=varKnee, controlAttack=varAttack))
				varLoud = np.abs(varX) > 1e-6
				varLevel = 20 * np.log10(np.abs(varX[varLoud]))
				varLimit = 10 ** (staticCurveDb(varLevel, varThreshold, varRatio, varKnee) / 20)
				varExcessDb = 20 * np.log10(np.abs(varOut[varLoud]) / varLimit).max()
				with self.subTest(attack=varAttack, knee=varKnee):
					self.assertLessEqual(varExcessDb, 0.001)

	def _gainAroundSpike(self, **paramControls):
		"""Constant -40 dB signal with one full-scale sample at 0.5 s; returns the gain (dB) per sample."""
		varX = np.full(int(1.5 * varSr), 0.01)
		varSpike = int(0.5 * varSr)
		varX[varSpike] = 1.0
		varOut = samplesOf(self.run_(sound(varX), **paramControls))
		return 20 * np.log10(varOut / varX), varSpike

	def test_attack_starts_before_the_peak(self):
		varGain, varSpike = self._gainAroundSpike(controlAttack=10.0)
		varAttack = int(0.010 * varSr)
		self.assertGreater(varGain[varSpike - 2 * varAttack], -0.01)  # untouched before the lookahead
		self.assertLess(varGain[varSpike - varAttack // 2], -1.0)      # already reducing half an attack before
		# full reduction at the peak: 0 dB in -> -24 + 24/4 = -18 dB out
		self.assertAlmostEqual(varGain[varSpike], -18.0, delta=0.1)

	def test_release_recovers_90_percent(self):
		varGain, varSpike = self._gainAroundSpike(controlAttack=1.0, controlRelease=200.0)
		varAfter = varGain[varSpike + int(0.200 * varSr)]
		self.assertAlmostEqual(varAfter / -18.0, 0.1, delta=0.02)

	def test_stereo_is_linked(self):
		varLeft = tone(-6, 1.0)
		varRight = 0.1 * tone(-6, 1.0, 1500.0)
		varOut = samplesOf(self.run_([sound(varLeft), sound(varRight)]))
		varMid = slice(int(0.3 * varSr), int(0.7 * varSr))
		varGainL = np.median(varOut[0][varMid] / varLeft[varMid])
		varGainR = np.median(varOut[1][varMid] / varRight[varMid])
		self.assertAlmostEqual(varGainL, varGainR, delta=1e-4)


if __name__ == '__main__':
	unittest.main()
