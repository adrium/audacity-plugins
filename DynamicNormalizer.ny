;nyquist plug-in
;version 3
;type process
;name "Dynamic Normalizer..."
;author "Adrium"

;control controlFrameLen "Frame Length" real "(ms)" 500.0 50.0 2000.0
;control controlSmooth "Smoothing" int "(frames each side)" 10 0 50
;control controlPeak "Target Peak" real "(dB)" -0.5 -12.0 0.0
;control controlMaxGain "Max Gain" real "(dB)" 20.0 0.0 40.0


;; Signal for peak detection. Stereo is linked: the louder channel at each sample.
;; Mono needs no s-abs: op-peak already ignores the sign.
(defun getDetectorSignal (paramSig)
	(if (arrayp paramSig)
		(s-max (s-abs (aref paramSig 0)) (s-abs (aref paramSig 1)))
		paramSig))


;; Gain (dB) each frame needs for its peak to hit the target, capped at max gain.
;; Silence is appended up to a whole number of frames: snd-avg only measures a
;; last partial frame if it is at least half a frame long.
(defun getFrameGains (paramSig paramT0 paramSR paramFrameSamps paramNumFrames paramTargetDb paramMaxGainDb)
	(let ((varPeakSnd
				(snd-avg
					(snd-add (getDetectorSignal paramSig)
						(snd-const 0.0 paramT0 paramSR (/ (float (* paramNumFrames paramFrameSamps)) paramSR)))
					paramFrameSamps paramFrameSamps op-peak))
			(varGains (make-array paramNumFrames))
			(varPeak 0.0))
		(dotimes (varI paramNumFrames varGains)
			;; one value per frame: the peak of that frame's samples (nil once ended)
			(setf varPeak (or (snd-fetch varPeakSnd) 0.0))
			(setf (aref varGains varI)
				(if (> varPeak 1.0e-9)
					(min paramMaxGainDb (- paramTargetDb (linear-to-db varPeak)))
					paramMaxGainDb)))))


;; Sliding window over +/- paramHalf frames:
;; 'min      = smallest value,
;; 'binomial = weighted average with binomial weights C(2m, m + d), d = -paramHalf .. paramHalf:
;;             the middle of row 2m of Pascal's triangle, a close approximation of a
;;             Gaussian with sigma = sqrt(m / 2), exactly 0 beyond the window.
;;             m = max(paramHalf, round(2 * paramHalf^2 / 9)) makes the window hold
;;             about +/- 3 sigma (sigma about paramHalf / 3), as usual for Gaussian
;;             smoothing. For paramHalf <= 4, m = paramHalf: the whole row 2 * paramHalf.
;; Near the edges the window shrinks to the frames that exist, and the
;; weighted sum is divided by the weights actually used.
(defun windowFilter (paramIn paramNum paramHalf paramMode)
	(let ((varM (max paramHalf (round (/ (* 2.0 paramHalf paramHalf) 9.0))))
			(varWeights (make-array (1+ (* 2 paramHalf))))
			(varOut (make-array paramNum))
			(varLo 0)
			(varHi 0)
			(varAcc 0.0)
			(varWeight 0.0)
			(varWeightSum 0.0))
		;; binomial weights outward from the centre (= 1), mirrored to both sides:
		;; w[d+1] = w[d] * (m - d) / (m + d + 1); no factorials, so no overflow
		(setf (aref varWeights paramHalf) 1.0)
		(dotimes (varD paramHalf)
			(setf (aref varWeights (+ paramHalf varD 1))
				(/ (* (aref varWeights (+ paramHalf varD)) (- varM varD)) (float (+ varM varD 1))))
			(setf (aref varWeights (- paramHalf varD 1)) (aref varWeights (+ paramHalf varD 1))))
		(dotimes (varI paramNum varOut)
			(setf varLo (max 0 (- varI paramHalf)))
			(setf varHi (min (1- paramNum) (+ varI paramHalf)))
			(cond
				((eq paramMode 'min)
					(setf varAcc (aref paramIn varLo))
					(do ((varJ (1+ varLo) (1+ varJ)))
						((> varJ varHi))
						(setf varAcc (min varAcc (aref paramIn varJ))))
					(setf (aref varOut varI) varAcc))
				((eq paramMode 'binomial)
					(setf varAcc 0.0)
					(setf varWeightSum 0.0)
					(do ((varJ varLo (1+ varJ)))
						((> varJ varHi))
						(setf varWeight (aref varWeights (+ (- varJ varI) paramHalf)))
						(setf varAcc (+ varAcc (* varWeight (aref paramIn varJ))))
						(setf varWeightSum (+ varWeightSum varWeight)))
					(setf (aref varOut varI) (/ varAcc varWeightSum)))
				(t
					(error "windowFilter: paramMode must be 'min or 'binomial, not" paramMode))))))


;; Gain envelope at audio rate: a breakpoint at the centre of each frame,
;; straight lines in between. Times are sample counts relative to paramT0.
(defun makeGainEnv (paramGainsDb paramNum paramFrameSamps paramLen paramT0 paramSR)
	(let ((varList nil)
			(varStart 0))
		;; hold the first gain from the start
		(push 0 varList)
		(push (db-to-linear (aref paramGainsDb 0)) varList)
		(dotimes (varI paramNum)
			(setf varStart (* varI paramFrameSamps))
			(push (/ (+ varStart (min paramLen (+ varStart paramFrameSamps))) 2) varList)
			(push (db-to-linear (aref paramGainsDb varI)) varList))
		;; hold the last gain to the end
		(push paramLen varList)
		(push (db-to-linear (aref paramGainsDb (1- paramNum))) varList)
		;; snd-pwl lists end with a time (value 0 after it)
		(push (1+ paramLen) varList)
		(snd-pwl paramT0 paramSR (reverse varList))))


(defun peakLevel (paramSig)
	(let* ((varLen (truncate len))
			(varSR *sound-srate*)
			(varT0 (snd-t0 (if (arrayp paramSig) (aref paramSig 0) paramSig)))
			(varFrameSamps (max 1 (round (* controlFrameLen 0.001 varSR))))
			;; ceiling division
			(varNumFrames (/ (+ varLen varFrameSamps -1) varFrameSamps))
			(varHalf controlSmooth)
			(varGains nil))
		(if (< varLen 2)
			paramSig
			(progn
				(setf varGains (getFrameGains paramSig varT0 varSR varFrameSamps varNumFrames controlPeak controlMaxGain))
				;; The min filter is one frame wider than the average, so the smoothed gain
				;; never exceeds what this frame or its neighbours allow (no overshoot).
				(setf varGains (windowFilter varGains varNumFrames (1+ varHalf) 'min))
				(setf varGains (windowFilter varGains varNumFrames varHalf 'binomial))
				;; mult with a stereo array multiplies each channel by the same envelope
				(mult paramSig (makeGainEnv varGains varNumFrames varFrameSamps varLen varT0 varSR))))))


(peakLevel s)
