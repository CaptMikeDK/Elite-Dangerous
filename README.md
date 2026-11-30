# EDCombatTally

A live in-game overlay for Elite Dangerous via [EDMCModernOverlay](https://github.com/rubbernuke/EDMCModernOverlay): combat tally, Horizons materials running low, contracts, vouchers and Powerplay progress.

![EDCombatTally overlay example](overlay-example.png)

## Features

- **Combat tally** — kills, credits, Powerplay merits, per-hour rates, combat rank, massacre contracts and unsold vouchers. `Kills`, `Earned` and `Merits` are highlighted; combat rank sits above `Kills`.
- **Horizons materials box** — centred `Ctrl+M` panel listing Raw/Manufactured/Encoded materials below a threshold, with type and unit totals.
- **Independent hotkeys** — `Ctrl+C` toggles the tally, `Ctrl+M` toggles the materials box. Both start hidden; boarding a ship shows a 20-second reminder. Toggles work only while Elite is focused, with no global hook and no swallowed keys.
- **Session handling** — `Undocked`, a live `Shutdown` or a status-line click resets kills/credits/merits. The timer runs only while hardpoints are deployed.

## Install

1. Copy the `EDCombatTally` folder into `%LOCALAPPDATA%\EDMarketConnector\plugins\`.
2. Install/enable EDMCModernOverlay and run Elite in Windowed or Borderless mode.
3. Restart EDMC. `settings.ini` reloads in ~5 seconds; `load.py` edits need a restart.

## Settings

Edit `settings.ini` next to `load.py`. Defaults:

```ini
[tally]
modifier = ctrl
key = c
opacity = 80
text_opacity = 60

[materials]
modifier = ctrl
key = m
opacity = 80
text_opacity = 60
low_threshold = 30

[box]
width = 320
line_height = 18
padding = 8
border_color = #60a05200
```

Your active file uses tally `opacity = 30` / `text_opacity = 70` and materials `opacity = 70` / `text_opacity = 50` / `low_threshold = 20`. The file also has `[monitor]`, `[position]` and `[powerplay]` sections; legacy `[hotkey]` and `[box]` values remain fallbacks for the tally.

<img width="333" height="412" alt="image" src="https://github.com/user-attachments/assets/3abfd75c-aebf-4966-b5ac-d9e9eb339f99" />


## Data and notes

State is saved in the plugin folder: `tally.json`, `claims.json`, `missions.json`, `powerplay.json` and `materials.json`. Material counts come from the login `Materials` event and stay current through pickup, discard and crafting events. Alpha colours and Eurocaps font require EDMCModernOverlay (`overlay_client/fonts/preferred_fonts.txt`). If nothing appears, press a hotkey or board your ship; doubled text usually means stale `overlay_client` processes.
