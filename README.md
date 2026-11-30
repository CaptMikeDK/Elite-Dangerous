# EDCombatTally

An [EDMarket Connector](https://github.com/EDCD/EDMarketConnector) plugin that shows a live combat tally as an in-game overlay via [EDMCModernOverlay](https://github.com/rubbernuke/EDMCModernOverlay). It tracks kills, credits, Powerplay merits, massacre contracts, outstanding vouchers, and Horizons materials running low.

## Features

- **Session tally** — kills, credits earned (bounties + combat bonds), Powerplay merits, and per-hour rates. A fresh session starts when you undock or click the EDMC status line; the tally is cleared when the game shuts down. The timer starts/resumes when you deploy hardpoints and pauses when you store them, so rates use active combat time.
- **Combat rank** — current combat rank and percentage toward the next rank, read from EDMC's live rank state and shown in soft light blue directly above `Kills`.
- **Horizons materials box** — a centred `Ctrl+M` panel listing only Raw/Manufactured/Encoded materials below a configurable threshold (30 by default). Rows under 4 use the soft-red `Kills` colour, other low rows use ED-style amber/orange, and a `Total: <types> types | <units> units` line is shown. Starts hidden.
- **Auto-fit overlay** — a compact panel that grows to fit the visible lines, with one blank spacer row under the headline and no other blank rows.
- **Massacre contracts** — one line per active target faction with kills still needed (stacked contracts for the same faction share kills, counted once).
- **Outstanding vouchers** — count and value of bounties/bonds not yet handed in. `RedeemVoucher` journal events consume the oldest vouchers first, and claims persist across resets and EDMC restarts.
- **Powerplay progress** — session merits, merits earned this Powerplay cycle (Thursday 07:00 UTC reset), current rank, merits to the next rank, and distance to the Inara Li Yong-Rui top-10% cutoff.
- **EDMC status line** — the same stats in the main EDMC window; click it to start a new session.
- **Independent hotkeys** — `Ctrl+C` toggles the combat tally and `Ctrl+M` toggles the centre inventory-materials box while Elite is focused. Both overlays start hidden. Both combos, background opacities, text opacities and the inventory cutoff are configurable in `settings.ini`. No key is swallowed, so copying still works elsewhere. The larger `COMBAT TALLY` headline and the bottom hotkey hint are centred; other lines stay left-aligned.
- **Ship-entry reminder** — boarding a ship (or loading straight into one) briefly shows a small centre box listing those two hotkeys for 20 seconds, then it disappears without touching the overlays you have toggled on.

## Installation

1. Copy the `EDCombatTally` folder into EDMC's plugins folder:
   ```
   %LOCALAPPDATA%\EDMarketConnector\plugins\
   ```
2. Ensure **EDMCModernOverlay** is installed and enabled. The legacy EDMCOverlay client also works, but transparent colours and the Eurocaps font require EDMCModernOverlay.
3. Restart EDMC, then launch Elite Dangerous in **Windowed** or **Borderless** mode — the overlay cannot draw over a fullscreen-exclusive game.

No extra Python packages are needed — the plugin uses only the standard library plus EDMC/overlay APIs.

Settings edits reload within ~5 seconds. Changes to `load.py` require an EDMC restart.

## Configuration

Settings live in `settings.ini` next to `load.py`. The block below shows the built-in defaults; missing or invalid values fall back to these defaults. Your active file currently overrides some of them, as noted after the block.

```ini
[tally]
modifier = ctrl          ; ctrl, alt, shift or none
key = c                  ; a-z, 0-9, f1-f12, space, tab, etc.
opacity = 10             ; tally background: 0 = see-through, 100 = solid
text_opacity = 15        ; tally text: 0 = invisible, 100 = solid

[materials]
modifier = ctrl
key = m                  ; independent materials-box toggle
opacity = 80             ; materials background
text_opacity = 60        ; materials text
low_threshold = 30       ; list materials with fewer than this many units

[monitor]
width = 2560             ; your screen resolution in pixels
height = 1440

[position]
horizontal = left        ; left, center or right
vertical = center        ; top, center or bottom
margin_x = 24            ; pixels from the screen edge (or offset from center)
margin_y = 0

[box]
text_opacity = 60        ; legacy fallback when an overlay has no text_opacity
border_color = #60a05200 ; dark orange (#a05200) at ~38% alpha; 8-digit hex is #AARRGGBB
border_thickness = 1     ; thinnest whole-pixel stroke the overlay accepts
width = 320              ; minimum box width; the box grows to fit the longest line
line_height = 18         ; compact vertical spacing between text rows
padding = 8              ; padding around the text

[powerplay]
top10_merits = 951695    ; Li Yong-Rui top-10% cutoff (rank ~788 of ~7,875)
```

Your active `settings.ini` currently uses tally `opacity = 30` / `text_opacity = 70` and materials `opacity = 70` / `text_opacity = 50` / `low_threshold = 20`. The hotkeys are `Ctrl+C` and `Ctrl+M`. These live values control the plugin; the defaults above apply only when a value is missing or invalid.

Update `top10_merits` when the leaderboard cutoff moves. The `Cycle` counter rolls over at Thursday 07:00 UTC (`WEEKLY_RESET_WEEKDAY` / `WEEKLY_RESET_HOUR_UTC` in `load.py` if Frontier shifts the tick). To include merits earned before this line existed, set `week_baseline` in `powerplay.json` to `lifetime merits - weekly earned` (e.g. `837336 - 14506 = 822830`). Each `opacity` value is converted to an alpha byte, so 80% becomes the 8-digit fill `#cc000000` (alpha first, then black). `text_opacity` is converted the same way for that overlay's text colours (60% → `#99` + the RGB value). Older files with `[hotkey]` and `[box]` opacity/text_opacity still work as fallbacks.

## Overlay lines

The panel only draws lines that have content. With no contracts active it looks like:

```
COMBAT TALLY  0:12:34

Combat: Master (14% to next rank)
Kills: 20   (96/hr)
Earned: 1.50M cr   (7.2M/hr)
Merits: 3,910   (18.7k/hr)
Pledged to: Li Yong-Rui
Cycle: 24,500 merits
Rank 107->108: 1,664 merits
Top10: 114,359 to go
Contracts 0 | 0 kills left
Unsold: 2 to hand in (1.07M cr)
Ctrl+C to toggle
```

`Kills`, `Earned` and `Merits` now use white text over a faint tinted strip behind the whole row. The strips keep the original soft-red, green and amber headline colours at about 28% of `[tally] text_opacity`, so the three stats stand out while the numbers stay maximally readable. The strips disappear with their lines or when the tally is hidden. `Merits` is the current session (reset when you undock); `Cycle` is merits earned in the current Powerplay cycle since the Thursday 07:00 UTC reset and survives undocks and EDMC restarts. The `Combat` line sits directly above `Kills` in soft light blue (`#a8d8ff`); it is omitted until EDMC has rank data; the percentage is progress toward the next rank (the journal's `Progress` value, so `14%` means 14% of the way there). Active contracts add a line such as `Contract: 9 kills left - East India Company`. The headline and the last line (the hotkey hint) are centred in the panel; the hint is built from `[tally]` in `settings.ini` and updates when the settings reload.

Width and height are auto-fitted from the visible lines plus the title spacer: `width` is a minimum, and the panel expands for longer text or more rows.

## Horizons materials box

Press **Ctrl+M** (configurable in `[materials]`) while Elite is focused to show or hide a separate, auto-fit box at the centre of the *visible* overlay area. It starts hidden and is independent of the tally: hiding one leaves the other alone. Its background uses `[materials] opacity` and its text uses `[materials] text_opacity`. Both combos are edge-detected passively — no global hotkey is registered and no key press is swallowed.

EDMCModernOverlay's `fill` scale mode enlarges the 1280×960 legacy canvas to cover the screen, so on a 2560×1440 monitor only the top 720 canvas rows are visible. The materials box uses `visible_canvas_center()` to centre on that visible region (canvas `y=360`) instead of the full canvas midpoint (`y=480`). Its `materials_panel_geometry()` also accounts for Modern Overlay treating legacy rect `w`/`h` as screen pixels while text positions stay in canvas units, so the border is centred on the text rather than sitting left and high. `fit` mode uses the normal canvas centre and rect sizing. The mode is read from `EDMCModernOverlay\overlay_settings.json` on each refresh, so changing it there takes effect without an EDMC restart.

The box lists only materials below `[materials] low_threshold` (30 by default), grouped by category (`R` Raw, `M` Manufactured, `E` Encoded) and sorted by lowest count first. Rows with **fewer than 4 units** use the soft red from the `Kills` line; the remaining low rows use ED-style amber/orange (`#ffb000`). Both use `[materials] text_opacity`, independent of the tally. The total line shows both the number of material types below the threshold and their combined unit count, e.g. `Total: 29 types | 209 units`. If there are more rows than fit on the canvas, the lowest-count rows are shown with a `+N more under <threshold>` overflow line, and the total still covers every low material.

Counts come from the login `Materials` journal event, then `MaterialCollected`, `MaterialDiscarded`, `Synthesis` and the engineering ingredient events keep them current. On plugin start the plugin also reads the newest journal `Materials` snapshot and replays later material events, so the box is useful even if EDMC missed the login event. The inventory is saved to `materials.json`. Change `low_threshold` in the `[materials]` section to alter the cutoff; it also updates the box title, overflow text and totals, and reloads within about 5 seconds.

## Ship-entry hotkey reminder

Both overlays are hidden when EDMC starts the plugin. Boarding a ship shows a small centre box listing the current `Ctrl+C` (tally) and `Ctrl+M` (inventory materials) combos for **20 seconds**, then it disappears. This is triggered by a live `Embark` event with `SRV: false`, a live `LoadGame` event, or a Status.json change into the main ship. Journal lines that are older than ~15 seconds or predate the plugin start are ignored, so opening EDMC in an existing ship does not show the reminder at startup.

The reminder uses `[materials] opacity` for its background, `[materials] text_opacity` for its text and the same centre-visible-area geometry as the materials box. It never changes which overlays are toggled on. Change `HOTKEY_HELP_SECONDS` near the top of `load.py` to alter the 20-second duration; like other `load.py` edits, that requires an EDMC restart.

## Session data

The plugin keeps state in JSON files in the plugin folder:

| File | Contents |
| --- | --- |
| `tally.json` | Session kills/credits/merits and timer (including stored-weapon pauses). |
| `claims.json` | Outstanding voucher amounts still waiting to be handed in (`{"vouchers": [1015198, 53341]}`). |
| `missions.json` | Active massacre contracts (mission ID, target faction, total/done kills). |
| `powerplay.json` | Current Power, rank, lifetime merits, and the cycle baseline/timestamp used for the `Cycle` line. |
| `materials.json` | Horizons Raw/Manufactured/Encoded material counts used by the centred `Ctrl+M` box. |

Data survives EDMC restarts. An `Undocked` journal event (or clicking the EDMC status line) resets the session tally; a live `Shutdown` event clears it when you exit the game. The timer only runs while your hardpoints are deployed. Claims, contracts, and Powerplay data are **not** cleared by either reset.

`Earned` and `Kills` are session-only counters: they return to `0` when you undock, click the status line to reset, or exit the game, but survive EDMC restarts via `tally.json`. `Unsold` is different: it tracks vouchers you can still hand in. EDMC does not replay old journal entries, so vouchers earned before the plugin was running cannot be detected automatically. Edit `claims.json` to match the in-game Claims screen (one voucher amount per entry); bounty/combat-bond vouchers are then subtracted as you hand them in. Powerplay vouchers such as Team Trade are not reported in the journal, so remove those entries from `claims.json` manually.

## How it works

- **Journal events** — `Undocked` resets kills, credits, merits and the session timer; a live `Shutdown` does the same when the game exits (old replayed shutdowns are ignored). `Bounty` and `FactionKillBond` increment kills/credits and add vouchers (duplicate adjacent `FactionKillBond` lines are ignored). `Powerplay` / `PowerplayMerits` update rank and merits; the `Cycle` line is lifetime merits minus the baseline captured at the last Thursday 07:00 UTC reset. `Rank` / `Progress` / `Promotion` (or EDMC's cumulative `state["Rank"]["Combat"]` tuple) update the combat rank line. `MissionAccepted` / `MissionCompleted` / `MissionFailed` track contracts. `RedeemVoucher` removes handed-in bounty/combat-bond vouchers. `Materials`, `MaterialCollected`, `MaterialDiscarded` and synthesis/engineering ingredient events maintain the centre materials box. `Scan`, `Scanned` and `UnderAttack` events no longer draw an overlay.
- **Status.json** — hardpoint deployment starts or resumes the session timer; storing weapons pauses it and saves the accumulated active time, so menus, docking and travel do not inflate the `/hr` rates.
- **Overlay** — the panel and text refresh every 5 seconds through the legacy `edmcoverlay.Overlay` API. The tally panel is one stroked rect auto-fitted by `panel_geometry()`; the materials box uses `materials_panel_geometry()` so it centres correctly in Modern Overlay's visible area. The `COMBAT TALLY` and materials headlines are sent at `size="large"` (one step above `normal`); other tally and materials lines stay at `normal`. Text is drawn on a 1280×960 virtual canvas that Modern Overlay scales to your screen; `centred_text_x()` keeps titles and hints centred. The inventory box uses its own `edct-mat-*` ids and the visible-area centre, and the ship-entry reminder uses `edct-help-*` ids, so they do not collide with the tally. IDs that are no longer displayed are explicitly cleared so stale text or highlight strips do not linger. The old `edct-radar-*` and `edct-scanmat-*` ids are cleared once on startup too, so a previous version's ring or panel cannot linger; no top-left shapes are drawn.

## Notes

- Log in with EDMC running to pick up your Powerplay rank and merits — the game's login `Missions` snapshot normally omits kill counts, so massacre contracts accepted while EDMC is closed cannot be restored.
- Alpha in `border_color`, the background fills and text colours requires EDMCModernOverlay; the legacy overlay ignores it. Each overlay's `text_opacity` prefixes its own text colours with an alpha byte (for example, 60% → `0x99`); `[box] text_opacity` is only the fallback. The border uses `#60a05200` (dark orange `#a05200` at ~38% alpha) because the overlay only accepts whole-pixel stroke widths, so `1` is the thinnest possible line — the alpha makes it look finer. Eight-digit colours are `#AARRGGBB` (alpha first), not `#RRGGBBAA`.
- **Font:** the overlay uses Elite's cockpit font (Eurocaps). This is set globally in EDMCModernOverlay via `overlay_client/fonts/preferred_fonts.txt`; changing it requires restarting EDMC. The overlay API does not support per-plugin fonts, so this changes all EDMCModernOverlay text, not only EDCombatTally. If you reinstall EDMCModernOverlay, recreate that file with the line `Eurocaps.ttf`.
- If text looks cramped, increase `line_height` or `padding`; if a line is clipped, raise the minimum `width`.

## Troubleshooting

- **"Could not import edmcoverlay"** in `EDMarketConnector-debug.log`: EDMCModernOverlay is not installed or not enabled.
- **Overlay does not appear in-game**: make sure Elite is in Windowed/Borderless mode and that the monitor resolution in `settings.ini` matches your screen. Nothing appearing at startup is expected — press the configured hotkey (`Ctrl+C` for the tally or `Ctrl+M` for the inventory box) to show an overlay, or board your ship to see the 20-second reminder.
- **Text still clipped**: raise `width` in the `[box]` section; it reloads within ~5 seconds. Restart EDMC only if you also edited `load.py`.
- **Text looks doubled/ghosted**: old EDMCModernOverlay client processes are still running after EDMC restarts. Open Task Manager and end all `overlay_client` Python processes except the pair whose parent is the current `EDMarketConnector.exe` (or reboot the PC and start EDMC fresh).
