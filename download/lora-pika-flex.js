// Official Pika H3 Flex · 6-step FL2VA + Ref2VA ComfyUI adapters (~1.96 GB each).
// Studio Settings → Models & downloads / LoRA list can install these too.
module.exports = {
  run: [
    {
      method: "fs.download",
      params: {
        uri: "https://huggingface.co/Pika-Labs/Pika-H3-Flex/resolve/ca45d99f9b1d1859ffb9dc1cd6bfaaa994257f56/comfy/loras/pika_h3_flex_fl2va_comfy_bf16.safetensors?download=true",
        dir: "../app/models/loras"
      }
    },
    {
      method: "fs.download",
      params: {
        uri: "https://huggingface.co/Pika-Labs/Pika-H3-Flex/resolve/ca45d99f9b1d1859ffb9dc1cd6bfaaa994257f56/comfy/loras/pika_h3_flex_ref2va_comfy_bf16.safetensors?download=true",
        dir: "../app/models/loras"
      }
    }
  ]
}
