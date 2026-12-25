"""Local H3 target-soundtrack conditioning, separate from reference audio."""
import torch
import torch.nn.functional as F
import comfy.audio
from comfy.nested_tensor import NestedTensor


class H3StudioSoundtrack:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"latent": ("LATENT",), "audio": ("AUDIO",), "audio_vae": ("VAE",)}}

    RETURN_TYPES = ("LATENT",)
    FUNCTION = "condition"
    CATEGORY = "H3 Studio/audio"

    def condition(self, latent, audio, audio_vae):
        samples = latent["samples"]
        if not isinstance(samples, NestedTensor) or len(samples.unbind()) != 2:
            raise ValueError("Soundtrack performance requires an H3 video/audio latent")
        video, target = samples.unbind()
        waveform = audio["waveform"][:1]
        if waveform.ndim != 3 or waveform.shape[-1] == 0:
            raise ValueError("Soundtrack is empty or invalid")
        channels = waveform.shape[1]
        if channels == 1:
            waveform = waveform.repeat(1, 2, 1)
        elif channels != 2:
            raise ValueError("Use mono or stereo soundtrack audio")
        rate = getattr(audio_vae, "audio_sample_rate", 32000)
        if audio["sample_rate"] != rate:
            waveform = comfy.audio.resample(waveform, audio["sample_rate"], rate)
        # H3 audio has 40 latent frames/second. Pad the waveform BEFORE
        # encoding, so the preserved tail represents silence, not zero latents.
        count = round(target.shape[-1] * rate / 40)
        waveform = F.pad(waveform[..., :count], (0, max(0, count - waveform.shape[-1])))
        encoded = audio_vae.encode(waveform.movedim(1, -1)).to(target)
        if encoded.shape[1:3] != target.shape[1:3] or encoded.shape[-1] < target.shape[-1]:
            raise ValueError("Audio VAE returned an incompatible H3 soundtrack latent")
        encoded = encoded[..., :target.shape[-1]].expand(target.shape[0], -1, -1, -1).clone()
        result = dict(latent)
        result["samples"] = NestedTensor((video, encoded))
        existing = latent.get("noise_mask")
        video_mask = existing.unbind()[0] if isinstance(existing, NestedTensor) else torch.ones_like(video)
        result["noise_mask"] = NestedTensor((video_mask, torch.zeros_like(encoded)))
        return (result,)


NODE_CLASS_MAPPINGS = {"H3StudioSoundtrack": H3StudioSoundtrack}
NODE_DISPLAY_NAME_MAPPINGS = {"H3StudioSoundtrack": "H3 Studio · Drive performance with soundtrack"}
