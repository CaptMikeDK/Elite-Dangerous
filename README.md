# EDCombatTally

EDCombatTally adds two optional in-game overlays to Elite Dangerous through [EDMarket Connector](https://github.com/EDCD/EDMarketConnector) and [EDMCModernOverlay](https://github.com/rubbernuke/EDMCModernOverlay): a live combat tally and a Horizons materials checklist. It reads EDMC's status and journal, so it never modifies game files. Both overlays start hidden; press `Ctrl+C` or `Ctrl+M` while Elite has focus, or board your ship to see a 20-second reminder.

![EDCombatTally overlay example](overlay-example.png)

## What it shows

- **Combat tally** — kills, credits earned from bounties and combat bonds, Powerplay merits, and per-hour rates. `Kills`, `Earned` and `Merits` use white text over coloured strips.
- **Combat rank** — current rank and progress to the next rank, in soft light blue directly above `Kills`. The next-rank merits row has its own soft light-blue highlight strip.
- **Contracts and vouchers** — one line per active massacre faction with kills still needed, plus unsold bounty/bond voucher count and value.
- **Powerplay** — session merits, cycle merits since the Thursday 07:00 UTC reset, rank, next-rank gap, and distance to the configured top-25% cutoff.
- **Current-system Powerplay** — `System`, `Power status` and `Merits here` rows. `Power status` compares the system with your pledge (`Reinforce`, `Acquire`, `Enemy` or `Unoccupied`); `Merits here` gives a `+` or `-` merit modifier for that system.
- **Horizons materials** — a separate centred box listing Raw/Manufactured/Encoded materials below a configurable threshold, with type and unit totals. Rows under 4 units use the soft-red `Kills` colour.

Example Powerplay rows:

```text
System: Ross 584
Power status: Reinforce (Li Yong-Rui Stronghold)
Merits here: + (Defence for Li Yong-Rui)
```

## Hotkeys

| Combo | Overlay |
| --- | --- |
| `Ctrl+C` | Combat tally |
| `Ctrl+M` | Horizons materials box |

Combos are configurable in `settings.ini`. They are polled passively while Elite has focus: no global hook is installed and no key press is swallowed, so `Ctrl+C` still copies normally elsewhere. Identical combos toggle their overlays together.

## Requirements

- [EDMarket Connector](https://github.com/EDCD/EDMarketConnector) installed and able to read your Elite journal.
- [EDMCModernOverlay](https://github.com/rubbernuke/EDMCModernOverlay) installed and enabled in EDMC. The older EDMCOverlay client still draws text, but alpha colours and the Eurocaps font need Modern Overlay.
- Elite Dangerous running in **Windowed** or **Borderless** mode. Overlays cannot draw over fullscreen-exclusive mode.

## Install

1. **Close EDMC** before copying plugin files.
2. Install EDMCModernOverlay by copying its plugin folder into `%LOCALAPPDATA%\EDMarketConnector\plugins\`. Start EDMC once, open **File → Settings → Plugins**, tick **EDMCModernOverlay**, and restart EDMC.
3. Copy this entire `EDCombatTally` folder into the same plugins directory. You should end up with:
   ```text
   %LOCALAPPDATA%\EDMarketConnector\plugins\EDCombatTally\load.py
   %LOCALAPPDATA%\EDMarketConnector\plugins\EDCombatTally\settings.ini
   ```
4. Start EDMC again. In **File → Settings → Plugins**, tick **EDCombatTally** if it is not already enabled, then restart EDMC.
5. Launch Elite in Windowed or Borderless mode. Press `Ctrl+C` for the combat tally or `Ctrl+M` for the materials box. Boarding a ship shows the hotkey reminder for 20 seconds.

To update later, close EDMC, replace the `EDCombatTally` folder, then reopen EDMC. Edits to `settings.ini` apply within about 5 seconds; edits to `load.py` require a full EDMC restart.

## Eurocaps font

Eurocaps is the angular Elite-style cockpit font used by this overlay's text. It is a **global EDMCModernOverlay font**, not a file that belongs inside `EDCombatTally`.

Your EDMCModernOverlay installation may already include it here:

```text
%LOCALAPPDATA%\EDMarketConnector\plugins\EDMCModernOverlay\overlay_client\fonts\Eurocaps.ttf
```

If that file is missing after installing or updating Modern Overlay:

1. Close EDMC.
2. Get a `Eurocaps.ttf` / `EUROCAPS.TTF` font file. Keep a copy from any older working EDMCModernOverlay folder if you have one; otherwise download the free "Euro Caps" font from a font source such as <https://www.fonts4free.net/euro-caps-font.html>.
3. Copy or rename the file to exactly `Eurocaps.ttf` in the folder above. On Linux, the filename must match that exact capitalisation.
4. In the same `fonts` folder, create or edit `preferred_fonts.txt` so it contains:
   ```text
   # Use Elite Dangerous' cockpit font (Eurocaps) for overlay text.
   Eurocaps.ttf
   ```
5. Restart EDMC and the overlay client. If the text still looks like a default Windows font, check that the file is directly in the `fonts` folder, is named `Eurocaps.ttf` (not `Eurocaps.ttf.ttf`), and that no stale `overlay_client` processes are running.

## Settings

Defaults are built into `load.py`; `settings.ini` overrides them. Missing or invalid values fall back to defaults.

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

[monitor]
width = 2560
height = 1440

[position]
horizontal = left
vertical = center
margin_x = 24
margin_y = 0

[box]
text_opacity = 60
border_color = #60a05200
border_thickness = 1
width = 320
line_height = 18
padding = 8

[powerplay]
top25_merits = 0
```

Your active file uses tally `opacity = 30` / `text_opacity = 70`, materials `opacity = 70` / `text_opacity = 50` / `low_threshold = 20`, and `[box] text_opacity = 50`. `opacity` is the panel's black background alpha; `text_opacity` sets the text alpha for that overlay. Set `[powerplay] top25_merits` to your top-25% cutoff to show the `Top25` line; `0` hides it. Legacy `[hotkey]` and `[box]` values remain fallbacks for the tally.

## Session rules

- `Undocked`, a live `Shutdown`, or a click on the EDMC status line resets kills, credits, merits and the timer. Replayed old shutdowns are ignored.
- The timer starts when hardpoints deploy and pauses when they are stored, so rates reflect active combat time.
- Claims, contracts and Powerplay data are never cleared by a tally reset.
- Material counts come from the login `Materials` event and stay current through pickup, discard, synthesis and engineering events.

## Saved data

Files live beside `load.py`:

| File | Contents |
| --- | --- |
| `tally.json` | Session kills/credits/merits and accumulated active time |
| `claims.json` | Unredeemed bounty/bond voucher amounts |
| `missions.json` | Active massacre contracts |
| `powerplay.json` | Power, rank, merits and weekly baseline |
| `materials.json` | Horizons material counts for the `Ctrl+M` box |

## Notes

- If overlay text loses the Elite-style look after an update, see **Eurocaps font** above.
- If nothing appears, press `Ctrl+C` or `Ctrl+M`, or board your ship to see the reminder. Ghosted/doubled text usually means stale `overlay_client` processes are still running.
- `Merits here` is an estimate from your pledged power and the current system's Powerplay state, not a running total of merits earned there: friendly systems are reinforcements (usually `-`), systems you are acquiring are `+`, enemy systems are `-` because merit activities there do not benefit you, and net undermining flips a friendly system to `+` via the defence bonus. `+ethos` appears for powers whose Combat ethos also gives a +50% bounty bonus; Li Yong-Rui uses Finance, so his systems do not get it.
- Update `[powerplay] top25_merits` when the leaderboard cutoff moves.
