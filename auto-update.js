// Menu switch for "Auto-update on Start".
// pinokio.js passes args.enable as "on" or "off". A boolean false used to
// arrive as the string "false", which is truthy, so the Off click wrote the
// marker again and the label stayed On.
module.exports = {
  run: [
    {
      method: "jump",
      params: {
        id: "{{args.enable === 'on' || args.enable === true ? 'enable' : 'disable'}}"
      }
    },
    {
      id: "enable",
      method: "fs.write",
      params: {
        path: ".auto-update",
        text: "Start pulls launcher updates while this file exists.\n"
      },
      next: null
    },
    {
      id: "disable",
      when: "{{exists('.auto-update')}}",
      method: "fs.rm",
      params: {
        path: ".auto-update"
      }
    }
  ]
}
