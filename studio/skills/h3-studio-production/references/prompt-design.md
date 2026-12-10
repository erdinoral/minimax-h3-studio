# Prompt design

Start from the requested output: style, visible subjects, location, one main action, camera and audio. Give interacting subjects stable names or clear visual identifiers. Describe what a viewer can observe, rather than motivations that never appear on screen. Preserve dialogue exactly and keep the user's requested language.

## Choose the model input mode

Text-only generation constructs the opening from words. A first-frame image fixes the starting composition; describe how that specific pose develops. First/last-frame generation needs a plausible movement path between endpoints. A subject reference supplies identity and appearance without necessarily fixing the opening composition. Do not describe these modes interchangeably.

The official base guide uses `integrated_multimodal_description`, `overall_soundscape`, then `non_diegetic_music`. Put ordered visual events and dialogue in the first, environmental/action sounds in the second, and audience-only score in the third. Use `N/A` for absent score; it does not remove dialogue or ambience. I2V also identifies the supplied opening frame. A shot uses `[Shot 1]`; subsequent cuts need increasing times inside the clip's duration.

Camera motion is physical language: a push moves the camera; a zoom changes focal length. Pick a readable movement that serves the action. Do not require a locked camera and orbit in the same shot. Time beats when pacing matters, but do not claim timestamps are hard animation keyframes.

For a camera angle or more than one setup, follow [shot coverage](shot-coverage.md) in both places: numbered shots inside a normal prompt, and the same five lines in each Continuum section when that mode is on. Keep the subject off center, and write a concrete viewpoint instead of the bare word Cinematic. The style phrase "Live-action, cinematic" is not an angle.

## Original first-frame example

The following is a starting example, not a validated quality preset. If the installed Studio rejects a Picture label without a separate reference list, use an ordinary opening-image instruction while retaining the first-frame API input. Do not duplicate the image as a subject reference merely to satisfy a text validator.

```text
For the target video, at 0.00 seconds, use the provided image as the exact opening frame of [Shot 1].

integrated_multimodal_description: [Shot 1] Live-action. A medium-wide view begins from the supplied courtyard image. The knight in the burgundy tabard steps toward the knight in navy and makes one diagonal sword strike. The navy knight receives the strike on his left-arm shield, yields one step and raises his sword to answer. The camera trucks slowly sideways while both figures remain visible from helmet to boots. Their armor and weapons retain their original appearance.

overall_soundscape: Rain, splashing footsteps and armor movement accompany a sharp blade-on-shield impact.

non_diegetic_music: N/A
```

## Multi-reference prompt contract

The official Ref2VA guide instead uses six sections: `subject_definitions`, `summary`, `retention_analysis`, `detailed_description`, `overall_soundscape`, `non_diegetic_music`. Assign each reusable character, prop or environment a stable Subject label. State what each reference supplies and which shots use it. Distinguish appearance, motion and audio roles. Check that every referenced index exists in the final ordered upload list.

The Studio may add bindings or format a structured shot itself. Inspect the final job/graph text before assuming the user's text was passed unchanged. Avoid maintaining a partial structured shot alongside a different authoritative raw prompt.

## Sources and limitations

Official guides, checked 2026-10-29:
- https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/docs/VIDEO_PROMPT_WRITING_GUIDE_base_en.md
- https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/docs/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md

This document summarizes field routing and adds independent production practice. It does not reproduce the official manuals. Compare the installed writer's output with current upstream guidance when exact formatting matters; no one template has been established as best for every checkpoint and scene.
