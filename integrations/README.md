# Optional integrations

These paths assume the [default install](../README.md#install).

### Claude Code

Merge the hooks in [claude-hooks.example.json](claude-hooks.example.json) into `~/.claude/settings.json`. Keep your existing hooks and settings. Start a new Claude Code session to load the changes.

### Kitty replies

Link the bridge into Kitty’s configuration directory.

```sh
mkdir -p ~/.config/kitty
ln -s ~/.local/share/hardline/src/bridge.py ~/.config/kitty/hardline_bridge.py
```

Add this line to `~/.config/kitty/kitty.conf` and start a new Kitty terminal.

```conf
map ctrl+shift+alt+f12 kitten hardline_bridge.py
```

**R** opens a draft. **Enter** sends to a verified foreground CLI prompt. **Ctrl + Y** copies the draft and focuses the terminal for manual paste. Handle approvals in the terminal. The bridge also enables interrupt and close actions.

For duplicate completion alerts, link [notifications.py](notifications.py) to `~/.config/kitty/notifications.py`. If you already have a filter, merge the logic instead. The filter checks that Hardline is live and tracking the foreground CLI.

### ASCII portraits

The default display is an animated signal. Film assets are excluded. [typeset.py](typeset.py) has fixed crops for three layouts. Use matching images you have permission to use in `src/stills/`.

| File | Dimensions | Layout |
| --- | --- | --- |
| `portrait.jpg` | 476 × 530 | Single close-up |
| `rooftop.png` | 1200 × 675 | Two agents |
| `reloaded.jpg` | 1600 × 800 | Three agents |

Install Pillow (`python-pillow` on Arch), then run `python3 integrations/typeset.py` from the repository. Close and reopen the panel. **P** cycles through the six slots. Missing slots keep the signal display.
