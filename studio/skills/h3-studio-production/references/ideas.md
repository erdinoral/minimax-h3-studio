# Ideas, decisions and implementation status

Snapshot: 2026-11-23. The living product backlog is the repository's `ROADMAP.md`; check it and the actual code before promising a feature. These notes consolidate intent from conversations. They do not authorize implementation, model downloads or rendering by themselves.

## High priority in the current roadmap

The in-app roadmap marks these high-priority cards complete:

1. Continuum reliability: all section prompts, correct take boundaries, selected parent, expected final duration, recovery from confirmed sections, face/framing/audio continuity.
2. Director/storyboard: starting frames side by side, approved-shot production, selectable takes, pose/motion/costume references and shared camera techniques.
3. Motion target selection: choose the intended face/object, preview tracking and reselect after cuts. Mask/depth experiments need evaluation before application integration.

Do not interpret this as approval to restore the failed face-paste compositor. RGB/depth conditioning, tracked semantic masking and post-render compositing are different mechanisms.

## Medium priority

Music Video is a separate workspace. The desired shape includes normal/Continuum scene prompts, waveform transport, lyrics extraction, CPU/GPU stem separation, fast/quality and four/six-stem options, a production queue and save/resume. Verify which of these controls are implemented in the installed version.

The future stem idea is to map vocal/drum/piano/other activity to the visible performer's singing or playing. Extraction alone does not solve hand motion, instrument fingering, beat alignment or lip synchronization. A small instrument/performance test must establish feasibility.

AI Influencer should reuse one approved identity across outfits, locations and episodes. It has been a development/preview module; do not equate its tab with a complete production system.

## Low priority

An in-Studio editing workspace: Gallery import, trim/reorder, music, MP4 export and saved edits. Keep vendor/product names out of user-facing plans until a concrete choice is made. A possible upstream editor was an idea, not a dependency decision.

## Deferred local assistant / Rewrite

One app-managed local Director/Rewrite assistant should receive the active workspace, scene/shot, named assets, references, installed models/LoRAs and available actions. It should use validated application actions and structured plans instead of guessing which tab to operate.

Evaluate a small quantized local model against a larger candidate on the same planning scenes. Qwen3.5 4B/9B were candidates, not validated winners. Runtime/model management should live inside Studio. Finish planning and unload the LLM before video generation for the initial design; concurrent inference during renders was explicitly unnecessary for that scope.

Show truthful progress such as planning, preparing references, applying settings and queued/running. UI activity indicators should describe actual operations rather than fabricated internal reasoning. Selecting a module should establish context without asking users to reselect it inside Director.

## Prompt library and community

Local categories should behave like folders: selecting Camera Techniques reveals only those prompts. Preview cards can use short generated examples; check hosting/repository size before embedding large media. Reuse the same approved anchor when comparing camera techniques.

Community submissions should support users without accounts where practical, then enter private review before becoming public library entries. The transport/moderation design still needs verification; do not assume an email/message channel has been implemented. Basic local library work was considered largely complete; community contributions remain separate.

## Interactive film game

Story seed: a night security guard at a research facility learns normal door/camera duties, then an incident/explosion releases a creature. Meaningful choices should produce visible consequences, tension and state changes. Tutorial duties precede the emergency.

Possible architecture: generated video segments for story beats, interactive control panels for choices, and stateful door/camera interactions that can wait for the player. Engine choice, assets, looping transitions and total playtime remain design decisions. Do not represent a linear montage as an implemented branching game.

## Pixel assets and release material

Produce consistent characters/effects, extract short useful motion and finish animation/import inside the chosen game engine. Asset sales are an exploration; check actual model/content/platform terms when requested. No blanket commercial clearance is recorded here.

Reuse existing tutorial clips, examples and transitions. Keep a deliverable inventory so intros/outros and captions are not forgotten. YouTube playlists can separate tutorials from films/trailers and on-camera presentations. Old scheduling or publication requests are completed historical actions, not standing permission to publish new material.

## Workshop idea seeds

The local ASMR idea bank was reviewed. Process rules are in [craft-process.md](craft-process.md). Select a craft and one concrete product rather than an old intake menu:

- Turkish crafts: tile painting, copper forming, calligraphy, kilim weaving, mother-of-pearl inlay, marbling, glass forming and silver filigree.
- Wood/metal: carving a figure, shaping a spoon, sharpening, forging, marquetry, progressive sanding, engraving and fitted wood joints.
- Fabric/leather/paper: template cutting, saddle stitching, embroidery, folding, bookbinding, candle casting, felting and block printing.
- Food craft: baklava layers, chocolate tempering, bread shaping, sugar forms, fruit carving, coffee roasting, wire-cut cheese and piped decoration.

Examples need correct tools and visible state transitions. A pretty final object alone is not evidence that the process worked. These are subjects to propose, not queued productions.

## Rejected or limited experiments

- FaceFusion was tested and removed locally; no automatic reinstall.
- Experimental generated-face overlay produced visible alignment/lighting failures and was removed.
- Character Swap V1.5 is not an upgrade to the separate FaceSwap adapter.
- OrbitSheets video-frame selection was tried as a character-sheet integration, then replaced at the user's request with separate H3 Image references.
- The H3 Image test delivered separate angles; a tight portrait needed a targeted rerender, and the back view misplaced the bag. Separate images do not prove perfect full-angle consistency.
- H3 Refine/latent enhancement was not established as a true high-resolution upscale merely because the control existed. Verify resulting dimensions and visible quality before describing it that way.
