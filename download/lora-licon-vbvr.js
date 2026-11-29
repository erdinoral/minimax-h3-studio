// Licon VBVR V2 · FL2VA / I2V object & action consistency (~142 MB).
// Studio Settings → Models & downloads / LoRA list can install this too.
module.exports = {
  run: [
    {
      method: "fs.download",
      params: {
        uri: "https://huggingface.co/LiconStudio/Minimax-H3-VBVR/resolve/a66990d2edd1dbb5861b0ef7be1ba7ab9d2529cb/H3-Licon-VBVR-I2V-V2.safetensors?download=true",
        dir: "../app/models/loras"
      }
    }
  ]
}
