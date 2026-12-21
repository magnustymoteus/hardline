# Hardline

A Matrix-inspired terminal overlay for **Codex CLI** and **Claude Code** on Hyprland.

Hardline stays hidden while agents work. When one replies or needs input, a small notification appears in the top-right corner. Hover to read the full message, or open the panel to inspect a session, review changes, and hand work to another agent.

## Install

Tested on Arch Linux with Hyprland 0.57 (Lua config) and Kitty 0.51. The included bindings activate on ultrawide displays with an aspect ratio of at least 2.2:1.

```sh
sudo pacman -S --needed git kitty python python-markdown-it-py python-wcwidth wl-clipboard libnotify
git clone https://github.com/magnustymoteus/hardline.git ~/.local/share/hardline
```

Add this line to `~/.config/hypr/hyprland.lua`, then run `hyprctl reload`.

```lua
dofile(os.getenv("HOME") .. "/.local/share/hardline/integrations/hardline.lua")
```

Start Codex in a terminal and press **Super + Alt + A**. Codex sessions are detected automatically. For Claude Code, direct replies, or custom ASCII portraits, see [Integrations](integrations/).

## Controls

| Key | Action |
| --- | --- |
| Super + Alt + A | Open, refocus, or close the panel |
| Super + Alt + H | Pause or resume tracking |
| Tab / Enter | Select an agent / focus its terminal |
| A / R | Check requests / draft a reply |
| L / T | Browse the agent tree / scroll the timeline |
| D / X | Review patches / see overlapping file edits |
| O / F | Message multiple agents / prepare a handoff |
| ? / Esc | Show all shortcuts / go back |

Group messages and handoffs require review and **Y** to send. Check the recipients, especially when several terminals share a project. File overlap warnings rely on reported edits and can miss shell commands.

## Local data

Hardline reads local session metadata and transcripts. The visible panel and inbox state live under `$XDG_RUNTIME_DIR/hardline`. Messages can appear in screenshots. Hardline makes no model requests of its own.

Run `~/.local/share/hardline/src/hardline status` to check detection, or `./tests/check` from the repository to run the offline tests.
