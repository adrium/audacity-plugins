;nyquist plug-in
;version 3
;type process
;name "Peak Compressor..."
;author "Adrium"

;control controlThreshold "Threshold" real "(dB)" -12.0 -60.0 0.0
;control controlRatio "Ratio" real "(:1)" 4.0 1.0 20.0
;control controlKnee "Knee" real "(dB)" 6.0 0.0 24.0
;control controlAttack "Attack (lookahead)" real "(ms)" 10.0 0.1 500.0
;control controlRelease "Release" real "(ms)" 200.0 1.0 5000.0


;; Lowest gain reduction (dB) the release stage works with; inaudible.
(setf varFloorDb 0.001)


;; Signal for peak detection. Stereo is linked: the louder channel at each sample.
;; Mono needs no s-abs: op-peak already ignores the sign.
(defun getDetectorSignal (paramSig)
	(if (arrayp paramSig)
		(s-max (s-abs (aref paramSig 0)) (s-abs (aref paramSig 1)))
		paramSig))


;; Peak of each block of paramStep samples (every sample is in exactly one block).
;; Silence is appended so the last, partial block is measured too.
;; Result: a sound at the block rate, SR / paramStep.
(defun getBlockPeaks (paramSig paramT0 paramSR paramDur paramStep)
	(snd-avg
		(snd-add (getDetectorSignal paramSig) (snd-const 0.0 paramT0 paramSR paramDur))
		paramStep paramStep op-peak))


;; Gain reduction (dB) each block needs, with a soft knee:
;;     (1 - 1/ratio) * over^2 / (over + knee)
;; where over = peak dB above the threshold (0 below it).
(defun getReductionDb (paramPeaks paramThresholdDb paramRatio paramKneeDb paramDur)
	(let* ((varThresholdLin (db-to-linear paramThresholdDb))
			(varThresholdSnd
				(snd-const varThresholdLin (snd-t0 paramPeaks) (snd-srate paramPeaks) paramDur))
			;; over = 20/ln(10) * (ln(max(peak, threshold)) - ln(threshold))
			(varOver
				(snd-scale (/ 20.0 (log 10.0))
					(snd-offset (snd-log (snd-maxv paramPeaks varThresholdSnd))
						(- (log varThresholdLin)))))
			;; over * over * 1 / (over + knee); the tiny minimum only avoids 0/0
			(varSoft
				(snd-prod (snd-prod varOver varOver)
					(snd-recip (snd-offset varOver (max paramKneeDb 0.0001))))))
		(snd-scale (- 1.0 (/ 1.0 paramRatio)) varSoft)))


;; Attack and release of the gain reduction. With r = reduction per block
;; and W = paramAttackBlocks:
;;
;; Attack (lookahead), two snd-avg passes:
;;     held[k] = max(r[k-W .. k])           (hold each peak's reduction for W blocks)
;;     att[k]  = mean(held[k .. k+W-1])     (ramp in over W blocks, ahead of the peak)
;; The reduction is complete when the peak arrives, and never below what a
;; block or the block before it needs. snd-avg windows look forward
;; (k .. k+size-1), so the input is delayed by W blocks with zeros in front.
;;
;; Release, one snd-follow pass (rise time 0, no lookahead):
;;     out[k] = max(att[k], out[k-1] * fallFactor, floor)
;; Rises pass through at once; falls are limited to 90% per release time.
;; snd-follow falls from 1 to the floor in its fall time; with floor
;; 0.001 = 0.1^3 that is 3 times as long as a 90% fall, hence 3 * release.
(defun applyEnvelope (paramReduction paramT0 paramAttackBlocks paramReleaseSec paramDur)
	(let* ((varRate (snd-srate paramReduction))
			(varShifted
				(snd-xform paramReduction varRate (+ paramT0 (/ paramAttackBlocks varRate))
					MIN-START-TIME MAX-STOP-TIME 1.0))
			(varPadded (snd-add varShifted (snd-const 0.0 paramT0 varRate paramDur)))
			(varHeld (snd-avg varPadded (1+ paramAttackBlocks) 1 op-peak))
			(varAttack (snd-avg varHeld paramAttackBlocks 1 op-average))
			(varFallTime (max 0.0 (- (* 3.0 paramReleaseSec) (/ 0.5 varRate)))))
		(snd-follow varAttack varFloorDb 0.0 varFallTime 0)))


;; Gain reduction (dB) to linear gain: 10 ^ (-dB / 20).
(defun reductionToGain (paramReductionDb)
	(snd-exp (snd-scale (/ (log 10.0) -20.0) paramReductionDb)))


(defun compressSignal (paramSig)
	(let* ((varLen (truncate len))
			(varSR *sound-srate*)
			(varT0 (snd-t0 (if (arrayp paramSig) (aref paramSig 0) paramSig)))
			(varAttackSamps (* controlAttack 0.001 varSR))
			;; blocks of at most 1 ms, and at least 4 blocks per attack
			(varStep (max 1 (min (round (* 0.001 varSR)) (round (/ varAttackSamps 4.0)))))
			(varAttackBlocks (max 1 (round (/ varAttackSamps varStep))))
			;; length of the zero padding, with room for the lookahead and the last block
			(varDur (/ (float (+ varLen (* varStep (+ (* 2 varAttackBlocks) 2)))) varSR))
			(varReduction nil))
		(setf varReduction (getBlockPeaks paramSig varT0 varSR varDur varStep))
		(setf varReduction (getReductionDb varReduction controlThreshold controlRatio controlKnee varDur))
		(setf varReduction (applyEnvelope varReduction varT0 varAttackBlocks (* controlRelease 0.001) varDur))
		;; snd-up interpolates linearly between blocks, back to the audio rate;
		;; mult with a stereo array multiplies each channel by the same gain
		(mult paramSig (snd-up varSR (reductionToGain varReduction)))))


(compressSignal s)
