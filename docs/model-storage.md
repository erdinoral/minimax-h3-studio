# Model storage

## Automatic temporary storage collection

Studio checks Continuum scratch storage at startup and every 60 seconds while
its production queue is idle. It uses the backend's ownership-aware cleanup API;
the backend also checks its own running/pending queue under its queue lock.
Only scratch marked deletable is collected. Live mappings, unknown files,
recoverable project/run data, models and finished videos are preserved. Older or
offline backends are skipped without blocking production. Cleanup errors appear
in the Studio log. New code takes effect after restarting Studio.

This bounds accumulation of unused scratch between jobs, not the working space
needed by a single render. Live caches can remain allocated while Comfy holds
their tensors; this collector does not force-unload them or interrupt a render.

## Installed models

Deleting a saved Director film or Music Video project also collects its unshared
input images/audio/video and music stem/lyrics/project-file caches. Other saved
projects, the asset library, Gallery and production history protect their
references. Running linked productions prevent project deletion. Cache workers
still running are retained. Only media explicitly mentioned by the deleted
record is considered; unrelated unsaved uploads are not swept on project delete.
Completed Gallery videos, exports and Continuum recovery states are not removed
by this input collector. Unreadable authoritative records stop collection.

Settings includes a Model storage section with installed weight filenames, folder groups, sizes and individual Delete buttons. LoRAs, optional base models and abandoned partial weight downloads can be removed. Deletion requires confirmation naming the file and its size.

Active H3 model files, core installation defaults and files required by queued jobs are protected. Switch to another installed engine before deleting an optional engine that is selected. Deletion is refused while generation or an in-app download is active; ComfyUI's queue is checked as well. Failure to read that queue blocks deletion. A file locked by the operating system remains untouched and reports an error.

Only individual weight files inside the configured model folders can be deleted. Directories, arbitrary paths, JSON settings and file symlinks are not accepted. Films, character cards and generated clips are retained. A card whose LoRA was deleted needs that adapter downloaded again or another adapter selected.

After deletion, model and LoRA lists refresh. Catalog entries remain available for redownload. Listed sizes are logical file sizes; shared hardlinks may keep disk blocks allocated until the final link is deleted. New engine integrations should add their storage folders and protect their selected/shared components through the same manager.
