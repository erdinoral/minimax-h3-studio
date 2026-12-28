# Studio workspace routing

Choose the workflow before writing prompts. Verify installed capabilities using the current OpenAPI schema and runtime, rather than assuming a button or model is available.

## Scene and Director

Scene suits one clip or an explicitly ordered Continuum sequence. Director suits named character/location cards, story planning, shot approval, chapters and saved film projects. Inspect the current film ID and existing shot IDs before mutation; check the film again before attaching delayed results.

Use the repository's `studio/schemas/h3-cinema-v1.example.json` or `h3-cinema-seamless-v1.example.json` for imports. Their `_instructions.production_skills` carry the second-by-second and coverage rules for AI authors who only see the JSON. Follow the actual parser's section and grouping contract. Validate import behavior on isolated data before replacing a live film. Return a concrete importable file when requested, not disconnected prompts that omit assets.

New location, time, camera cut or wardrobe setup generally needs a new rooted shot and a suitable opening frame. Use Continuum inside a continuous shot, not as a substitute for cuts between unrelated locations. Character and location references complement Continuum: they answer who/where, whereas continuation carries the current visual/motion state. A changed place must become visible on screen; repeating the previous ending cannot establish an arrival somewhere else.

Check grouping against intent: three five-second sections in one take should become one approximately fifteen-second output, not an unrelated five-second video plus a ten-second video. Confirm the assembled duration, all section prompts, parent links and selected takes. Never call separate clips manually concatenated with ffmpeg a native Continuum production.

### Evren hafızası / Story memory

In the Director film workspace, open Evren hafızası beside AI Yönetmen. Save one fact per line with a chapter and scene reference in rules, events, knowledge or threads. Keep episodes in the same Studio film to share notes. The film chat and AI chapter planner automatically retrieve selected notes and enabled scene excerpts for the configured LLM. Drafts remain provisional. Review new facts before entering them. This local store is separate from Codex Markdown and portable film exports. Deleting a film also deletes its notes. Check the running OpenAPI for /api/cinema/story-memory before using GET with film_id or PUT with film_id, current revision and all four fields. On conflict preserve edits and reconcile before saving.

## H3 Image character references

For the user's character-reference workflow, use H3 Image, not a video followed by frame selection. Create independent front, left, right, back and tight face images, attached separately to the character's reference list. A contact sheet is a separate optional deliverable, not a replacement for those images.

If an approved reference exists, condition all views on that same source. Without one, create a single identity anchor first and condition all views on it; do not independently invent five people. Use a head-and-shoulders crop for the portrait and full-body margins for other angles. Keep clothing and accessory placement fixed relative to the body. A front-worn bag must not migrate onto the back.

The local implementation uses `studio/lib/h3_image.py`, `build_reference_views`, and `/api/cinema/generate-sheet`; verify routing and the actual model rather than inferring from legacy internal names such as `qwen_sheet`. Native H3 Image is a distilled six-step model in this implementation; video draft/quality presets do not transfer to it. Check current model constants before using these values on another version.

The abandoned OrbitSheets video-frame implementation is not this user's chosen character-sheet method. An installed custom-node folder is not evidence that Studio is using it.

## Motion: three different operations

Motion Transfer follows a source video's performance using provided appearance references. FaceSwap uses a portrait for facial identity while requesting the source hair, clothing, framing, events and other people remain unchanged. An optional Motion background image keeps the source camera path and timing and asks the model to reshape only the background from that still; the still is appended after the character pictures and is not face-cropped. H3 regenerates frames, so exact preservation requires output review.

Character Swap replaces a character's broader appearance. Akatz V1.5 is a newer **Character Swap V1** checkpoint, not a newer version of the separate FaceSwap adapter. A clear full-body reference supplies wardrobe and proportions; a portrait alone leaves unseen clothing to inference. An extra face close-up can help only when the installed workflow supports its role and upload order.

Local filenames to distinguish, not silently stack:

- FaceSwap: `SS_FaceSwap_MiniMax_H3_REF2VA.safetensors`.
- Character Swap V1: `h3_character_swap_pro4500_1000.safetensors`.
- Character Swap V1.5: `h3_character_swap_v1.5.safetensors`.

Verify `v2v_role`, effective adapter filename/strength, source video, reference list and final graph. Selecting V1.5 in a UI is not proof that an existing or newly submitted job used it. When a button does nothing, inspect validation, required media, default prompt handling, catalog readiness and the network/server error before another render.

The removed experimental source-preservation step pasted a generated face over source footage. It produced alignment/lighting artifacts, especially around hands and cigarettes. Do not re-enable it or call it native FaceSwap. FaceFusion was a separate experiment and was removed locally; it is not a dependency of the working H3 path.

For segmented Motion, compare color and identity at joins. Continuum can carry more context than one last frame, but does not guarantee perfect joins. For final audio mux, keep the job-owned video snapshot; deleting a UI upload must not invalidate a running job's sound source.

## Audio Sync

Audio Sync is the voice hub. Prepare recordings, Edge TTS narration, RVC voice changes and saved voice presets there. Scene and Director character clips pick a saved ready voice; they do not own the narrator settings. A saved clip is attached through the existing Scene audio modes. Voice conversion changes the soundtrack and does not by itself regenerate the picture.

## Music Video and Sprites

Music Video combines song/character references, scene prompts, a waveform timeline, lyrics, stem processing and queued performance clips. Inspect actual endpoints and saved workspace state. Four/six-channel separation depends on the selected model: do not promise perfect isolation of everything inside an `other` stem. Stem-conditioned instrument gestures are a planned use case, not evidence that extracted drums/piano already drive accurate body animation.

The editable Music workspace keeps scene slots, selected alternatives, prompts and trims in project state. New production appends at the sequence end; regenerating a scene keeps its slot and previous take until a replacement is selected. Existing clips can be added from the music queue. Sequence preview uses the song clock. Final MP4 export is ordinary edit/concatenation with one song track, not a native Continuum run; Continuum can still generate the sections inside an individual scene. Trimming or changing order intentionally changes later song alignment and needs review.

In the current implementation, project state version 2 saves `edit_timeline` alongside song/character assets; version 1 remains readable. The export route is `POST /api/music-edit/export`, using a saved song `file_id` and ordered `clips` with `job_id`, `start`, `duration`, `trim_in`. It validates completed local media, trims, contiguous timing and song length, and returns a download URL. Recheck OpenAPI before using this contract in another version.

Sprites uses one approved character design for idle, walk, run, jump and other requested animations. Reuse the reference rather than generating a new character from text for every action. Review frame registration, feet, scale, background removal, loop boundary and engine import. Do not treat the user's asset-sales idea as blanket permission to publish or as a legal/licensing conclusion.

AI Influencer and Editing workspace proposals need status checks. A preview tab or roadmap item is not a finished generation feature.
