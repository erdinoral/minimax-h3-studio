# Local production decisions

Consolidated 2026-11-23. These are Erdin's project preferences and observed failure cases; current explicit instructions and live application state take precedence.

## Discover the actual installation

The working H3 Studio app has been `D:/pinokio/api/minimax-h3-studio.git`. The chat workspace `C:/Users/ERDIN/Documents/ChatGPT/minimax-h3-studio.git` is a different tree containing agent utilities, exported projects and experiments. Do not edit whichever happens to be cwd without checking the app process, git root and source files.

Recent ready URLs were Studio `http://127.0.0.1:42003` and ComfyUI `http://127.0.0.1:8188`; rediscover them from Pinokio/runtime logs. The resolved local pterm entrypoint was `D:/pinokio/bin/npm/pterm.cmd`. Use the available Pinokio skill for lifecycle. Read the selected repository's AGENTS instructions before code changes.

## Presets and limits

Fresh installs and Hardware setup Apply keep the working MiniMax stack: default INT8 FL2VA/Ref2VA, NVFP4 encoder, FP16 video VAE, FP32 audio VAE, Spectrum/Sparse/Sage on, Low VRAM off, Scene 736p / 20 steps. Do not switch a new machine to INT4 or auto INT8 VAE.

When the user says Taslak, use the actual complete draft preset, including its speed LoRA. Current drafts use six steps, Pika H3 Flex at 1.0 with the `lcm` sampler, and roughly 480p, with dimensions depending on source aspect. Scene draft selects Pika Flex FL2VA; Motion draft selects Pika Flex Ref2VA. Orta is 736p, 12 steps, `res_multistep`, and no speed LoRA for Scene generation. Motion Character Swap and Face Swap keep Pika Flex Ref2VA at 6 steps / `lcm` on every quality chip so the source shot stays locked; Orta still raises those jobs to 736p. Read the current preset implementation/catalog rather than reducing only the step count. Confirm effective Spectrum/Sparse/Sage settings; configured is not the same as runtime verified.

For quality video, use the requested quality profile and remove the draft speed adapter when that profile requires it. Content/style adapters are independent choices. Do not claim that every use above eight steps necessarily pixelates: a distilled adapter is tuned for a sampling recipe, and changing steps, scheduler or stacking adapters can change quality. Diagnose with controlled tests, not a universal step rule.

This machine has had memory problems with high-resolution long takes. For the quality narrator workflow the user repeatedly requested five-second clips, including 1088p. Use short sections as requested; a long final duration does not imply one equally long diffusion sample. This is a local production constraint, not a universal H3 maximum.

The user's workshop main-render example was twelve five-second sections, 768-class portrait output, twenty steps and no LoRA, with requested accelerators enabled. Do not replace a requested draft with that quality example or transfer it to H3 Image.

## References, dialogue and prompts

Use Studio H3 Image when the user asks Studio to create the anchor. Do not substitute an external generator and present it as Studio output. A separately requested image edit can use its requested tool.

Prepare the state just before the first action: raw clay before placement is not already-shaped pottery on a wheel. A bad anchor can force the wrong opening even when the later text sounds correct.

Use only the approved dialogue, speaker and language. No dialogue means no invented speech. Empty music (`N/A`) is not the same as removing all sound: workshop ASMR needs action-linked sound without score or narration. Do not add examples such as explosions to a generic FaceSwap prompt merely to say to preserve them; such words previously influenced generation.

When an outfit changes, create a wardrobe variant from the same approved identity and distinguish its card from a new person. Check the actual reference bindings, not just character names in text. If the identity's source file has disappeared, report that and choose a valid source rather than silently substituting another face.

## Execute and report

Check the queue and capture the job ID before monitoring. After a timeout or interruption, retrieve that same job; do not submit a duplicate. Retry canceled jobs only within the current user's authorization. Respect a current instruction not to monitor a render; do not convert a past chat's no-monitor instruction into a global default.

Do not restart a busy backend for an optional change. After completion, verify output files and attachment to the intended film/card. Preserve the current film if the user switches while a render is running. Reuse existing generated assets; do not repeatedly pay the local GPU cost for the same inputs without a reason.

Show what actually ran: models, adapters, dimensions, steps, sampler, seed, audio path and state. Keep observations separate from hypotheses. A CPU graph test is not a successful GPU render, and a still-frame inspection cannot validate motion or lip sync.

The user prefers sequential, understandable production plans and dislikes unannounced parallel generations. Move to broader production after the requested small test is reviewed, not because the queue accepts more jobs. Publishing, messaging and pushing remain separate actions requiring relevant current authorization.
