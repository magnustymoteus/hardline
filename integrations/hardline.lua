-- Hardline lives above ordinary tiles without taking focus on arrival.
hl.window_rule({
    name = "hardline",
    match = { class = "^hardline$" },
    float = true, pin = true, no_initial_focus = true, no_follow_mouse = true,
    no_anim = true, no_dim = true, no_blur = true, no_shadow = true,
    border_size = 0, rounding = 0,
    move = { "monitor_w - window_w - 16", "70" },
})

local link = '"$HOME/.local/share/hardline/src/hardline" '
local keys = {
    hl.bind("SUPER + ALT + A", hl.dsp.exec_cmd(link .. "toggle"), {desc="Hardline panel"}),
    hl.bind("SUPER + ALT + H", hl.dsp.exec_cmd(link .. "visibility"), {desc="Pause or resume Hardline"}),
}
local active
local function update()
    local wide = false
    for _, m in ipairs(hl.get_monitors()) do
        if m.enabled and m.height > 0 and m.width >= 2.2 * m.height then
            wide = true
            break
        end
    end
    if wide == active then return end
    active = wide
    for _, key in ipairs(keys) do key:set_enabled(wide) end
    hl.exec_cmd(link .. (wide and "wide" or "laptop"))
end

hl.on("hyprland.start", update)
hl.on("config.reloaded", update)
hl.on("monitor.layout_changed", update)
hl.on("monitor.added", update)
hl.on("monitor.removed", update)
