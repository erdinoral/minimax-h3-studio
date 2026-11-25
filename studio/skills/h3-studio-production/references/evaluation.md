# Controlled comparisons

Name the question before rendering: checkpoint quality, step count, Spectrum influence or prompt structure. Change one variable per comparison. Use the same source image, content, duration, dimensions, seed, sampler, scheduler, audio policy and adapters. Record the final graph's effective settings; different model families can interpret an identical seed differently.

For prompt A/B tests, keep the semantic task fixed. Do not give one format richer character detail, simpler action or a different camera. If both wording and layout change, label the experiment as a prompt-package comparison rather than proof that field labels alone caused the result.

Review full playback for timing, object contact and camera motion. Sampled frames can reveal anatomy or identity faults but cannot establish smooth movement or reliable audio. Compare the same moments in each clip and record both strengths and failures. Evaluate sound separately.

Use descriptive findings instead of unsupported numerical quality scores. Distinguish blur, broken limb geometry, wrong character identity, missed action and merely different artistic interpretation. Check duration/FPS before diagnosing a slow-looking video as a playback bug. A model may spread one gesture over the entire clip.

## Low-step and Spectrum example

An observed local duel test used Singularity v2 INT8, 736p, 8 seconds, 20 steps, res_multistep/simple and Spectrum video blend 0.50 with no LoRA. A subsequent 4-step run at the same settings showed pronounced blur and ripple artifacts. This does not isolate Spectrum: the reduced step count and its interaction with forecasting remain possible causes.

A useful next comparison is 4 steps with Spectrum disabled versus the same 4-step baseline. Then compare to the existing 20-step baseline. Do not assume a social-media four-step example used the same checkpoint, adapter, sampler or processing. No universal four-step quality recommendation has been validated by this skill.

## Acceptance and reporting

Choose a method only after it meets the user's scene requirements. For a general default, repeat on another seed and a different relevant scene. Keep sample count and tradeoffs visible. Never advertise perfect continuity, guaranteed realism, fixed render times or gains that were not measured on the user's hardware.

The documented procedures were grounded in local Studio operations; not every model, plugin combination, operating system or current marketplace agent has been tested. API inspection is the compatibility check for each installation.
