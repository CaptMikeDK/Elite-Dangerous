"""
EDCombatTally - EDMC plugin
Shows session kills and credits earned (bounties + combat bonds) as an
in-game overlay through EDMCModernOverlay (legacy EDMCOverlay also works,
since both expose the same `edmcoverlay.Overlay` client API).

Install:
  1. Put the EDCombatTally folder in EDMC's plugins folder
     (%LOCALAPPDATA%\\EDMarketConnector\\plugins\\) and restart EDMC.
  2. Make sure EDMCModernOverlay is installed and Elite is running in
     Windowed or Borderless mode.

The session tally (kills, credits, merits, timer) is saved to tally.json and
survives EDMC restarts; click the status line in EDMC to start a new session.
Both overlays start hidden. Ctrl+C toggles the combat tally and Ctrl+M toggles
a centred box of Horizons inventory materials below the configured threshold
(saved to materials.json). Each overlay has its own hotkey and background
opacity in settings.ini. Boarding a ship briefly shows a centre box with those
hotkeys.
"""
import configparser
import ctypes
import json
import logging
import os
import re
import sys
import time
import tkinter as tk
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

PLUGIN_NAME = os.path.basename(os.path.dirname(__file__))
PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
logger = logging.getLogger(f"EDMarketConnector.{PLUGIN_NAME}")

# ---- Overlay layout ----
# The overlay draws on a 1280x960 virtual canvas that EDMCModernOverlay scales
# to your screen. Position, hotkey and monitor size come from settings.ini.
CANVAS_W = 1280
CANVAS_H = 960
TEXT_SIZE = "normal"       # body lines keep the original size
TITLE_TEXT_SIZE = "large"  # only the COMBAT TALLY headline is one step bigger
LINE_HEIGHT = 18    # vertical space per text row on the overlay canvas (compact)
TITLE_SPACER_ROWS = 1  # one empty row under the headline for readability
TTL = 15            # seconds a line stays up; refreshed every REFRESH_SECONDS
REFRESH_SECONDS = 5
# Text colours are RGB; each overlay's text_opacity supplies the alpha prefix
# (legacy [box] text_opacity is the fallback).
BASE_TITLE = "#7fd4ff"    # light blue headline
BASE_COMBAT = "#a8d8ff"   # soft light blue for the combat-rank row
BASE_TEXT = "#ffffff"
BASE_KILLS = "#ff6666"    # readable soft red for the kills line
BASE_MONEY = "#7cfc00"
BASE_MERITS = "#ffb000"
BASE_MISSION = "#ff8a8a"
BASE_HINT = "#9fb3c8"     # muted hint at the bottom of the panel
TEXT_OPACITY = 60         # tally text opacity; legacy alias kept
TALLY_TEXT_OPACITY = 60
MATERIALS_TEXT_OPACITY = 60


def _text_colour(rgb: str, opacity: Optional[int] = None) -> str:
    percent = TEXT_OPACITY if opacity is None else opacity
    alpha = round(max(0, min(100, percent)) * 255 / 100)
    return "#{:02x}{}".format(alpha, rgb.lstrip("#").lower())


# Combat tally colours keep the original names for compatibility.
COLOR_TITLE = _text_colour(BASE_TITLE, TALLY_TEXT_OPACITY)
COLOR_COMBAT = _text_colour(BASE_COMBAT, TALLY_TEXT_OPACITY)
COLOR_TEXT = _text_colour(BASE_TEXT, TALLY_TEXT_OPACITY)
COLOR_KILLS = _text_colour(BASE_KILLS, TALLY_TEXT_OPACITY)
COLOR_MONEY = _text_colour(BASE_MONEY, TALLY_TEXT_OPACITY)
COLOR_MERITS = _text_colour(BASE_MERITS, TALLY_TEXT_OPACITY)
COLOR_MISSION = _text_colour(BASE_MISSION, TALLY_TEXT_OPACITY)
COLOR_HINT = _text_colour(BASE_HINT, TALLY_TEXT_OPACITY)

# Subtle tinted strips behind Kills/Earned/Merits. Their alpha follows the
# tally text opacity so they stay visible without competing with the text.
TALLY_STRIP_OPACITY = 17
TALLY_STRIP_KILLS = _text_colour(BASE_KILLS, TALLY_STRIP_OPACITY)
TALLY_STRIP_EARNED = _text_colour(BASE_MONEY, TALLY_STRIP_OPACITY)
TALLY_STRIP_MERITS = _text_colour(BASE_MERITS, TALLY_STRIP_OPACITY)
TALLY_STRIP_IDS = {
    "edct-kills": "edct-strip-kills",
    "edct-total": "edct-strip-earned",
    "edct-merits": "edct-strip-merits",
}
ALL_TALLY_STRIP_IDS = tuple(TALLY_STRIP_IDS.values())


def _tally_strip_colour(msg_id: str) -> str:
    if msg_id == "edct-kills":
        return TALLY_STRIP_KILLS
    if msg_id == "edct-total":
        return TALLY_STRIP_EARNED
    return TALLY_STRIP_MERITS


# The materials box has its own alpha so dimming it never dims the tally.
BASE_MATERIAL_LOW = BASE_MERITS  # ED-style amber/orange for low-stock rows
COLOR_MATERIAL_LOW = _text_colour(BASE_MATERIAL_LOW, MATERIALS_TEXT_OPACITY)
MATERIAL_COLOR_LOW = COLOR_MATERIAL_LOW  # explicit alias used by the box
MATERIAL_COLOR_CRITICAL = _text_colour(BASE_KILLS, MATERIALS_TEXT_OPACITY)
MATERIAL_COLOR_TITLE = _text_colour(BASE_TITLE, MATERIALS_TEXT_OPACITY)
MATERIAL_COLOR_TEXT = _text_colour(BASE_TEXT, MATERIALS_TEXT_OPACITY)
MATERIAL_COLOR_MONEY = _text_colour(BASE_MONEY, MATERIALS_TEXT_OPACITY)
MATERIAL_COLOR_HINT = _text_colour(BASE_HINT, MATERIALS_TEXT_OPACITY)

# ---- Box fills: black at a per-overlay opacity + thin coloured border ----
# Colours are hex (#RRGGBB or #AARRGGBB - Qt reads the first byte as alpha).
# Set from settings.ini [tally] and [materials]; legacy [box] opacity
# is the fallback. Defaults: 80% opaque black with a 1 px dark-orange line at
# ~38% alpha so it reads as a hairline. Alpha needs EDMCModernOverlay; the
# legacy overlays ignore it.
BG_FILL = "#cc000000"       # tally fill; legacy alias kept for compatibility
TALLY_BG_FILL = BG_FILL
MATERIALS_BG_FILL = BG_FILL
BG_BORDER = "#60a05200"     # A=0x60 (~38%), RGB=#a05200 dark orange
BORDER_THICKNESS = 1
BG_ID = "edct-bg"
PANEL_PAD = 8          # px of padding around the text
PANEL_W = 320          # minimum width in canvas px; auto-fit grows beyond this
# Legacy text is drawn ~1.5x the scale of legacy shapes by Modern Overlay,
# so the box needs this extra height to contain the normally-sized rows.
# The larger title still fits inside the first row's slack.
TEXT_SCALE = 1.5               # physical text pitch / canvas LINE_HEIGHT
CHAR_W = 9                     # screen px per normal Eurocaps character (auto-fit)
TITLE_CHAR_W = 11              # the larger headline is ~1.2x wider per character
CENTRE_FUDGE = 1               # canvas units; aligns text centre with the box centre
MAX_MISSION_LINES = 3          # one line per target faction, most kills left first
ALL_LINE_IDS = (
    "edct-title", "edct-kills", "edct-total", "edct-merits", "edct-cycle", "edct-combat",
    "edct-power", "edct-nextrank", "edct-top10", "edct-split", "edct-unsold",
    "edct-hotkey",
) + tuple(f"edct-mission{i}" for i in range(MAX_MISSION_LINES))

# ---- Retired top-left overlay ids ----
# The alert radar and the scanned-body materials panel that replaced it are both
# gone. Keep their ids only so a stale ring or panel from an older version can
# be expired once at startup; nothing is drawn here any more.
RETIRED_SHAPE_IDS = (
    "edct-radar-bg", "edct-radar-ring", "edct-radar-hair-h", "edct-radar-hair-v",
    "edct-radar-centre", "edct-radar-blip", "edct-scanmat-bg",
)
RETIRED_MESSAGE_IDS = (
    "edct-radar-alert", "edct-radar-scanner", "edct-radar-idle",
    "edct-scanmat-title", "edct-scanmat-system", "edct-scanmat-total",
    "edct-scanmat-hint",
) + tuple(f"edct-scanmat-{i}" for i in range(12))

# ---- Centre box: Horizons materials below the low threshold ----
MATERIALS_FILE = "materials.json"
MATERIAL_LOW = 30                # default; set by [materials] low_threshold in settings.ini
MATERIAL_CRITICAL = 4            # below this uses the soft-red Kills colour
MATERIAL_LINE_RATIO = 0.72       # tighter rows so the full low list fits the visible canvas
MATERIAL_TEXT_HEIGHT = 10        # logical height of one normal text row
MATERIAL_TITLE_TEXT = f"HORIZON MATERIALS < {MATERIAL_LOW}"
MAX_MATERIAL_LINES = 48          # id pool; the visible count is capped to fit the canvas
MATERIAL_TITLE_ID = "edct-mat-title"
MATERIAL_TOTAL_ID = "edct-mat-total"
MATERIAL_HINT_ID = "edct-mat-hint"
MATERIAL_BG_ID = "edct-mat-bg"
MATERIAL_LINE_IDS = (
    (MATERIAL_TITLE_ID, MATERIAL_TOTAL_ID, MATERIAL_HINT_ID)
    + tuple(f"edct-mat{i}" for i in range(MAX_MATERIAL_LINES))
)
MATERIAL_CATEGORY_MARK = {"Raw": "R", "Manufactured": "M", "Encoded": "E"}
MATERIAL_CATEGORY_ORDER = {name: i for i, name in enumerate(("Raw", "Manufactured", "Encoded"))}
# Events that consume material ingredients. Synthesis uses "Materials"; the
# engineering events use "Ingredients" - both are handled by the same helper.
MATERIAL_CRAFT_EVENTS = frozenset((
    "Synthesis", "EngineerCraft", "EngineerLegacyConvert", "EngineerApply", "TechnologyBroker",
))

# ---- Temporary hotkey reminder ----
# Both overlays start hidden. When the player boards a ship, a centre box
# lists the configured combos for HOTKEY_HELP_SECONDS, then disappears on its own.
HOTKEY_HELP_SECONDS = 20
HOTKEY_HELP_BG_ID = "edct-help-bg"
HOTKEY_HELP_TITLE_ID = "edct-help-title"
HOTKEY_HELP_TALLY_ID = "edct-help-tally"
HOTKEY_HELP_MATERIALS_ID = "edct-help-materials"
HOTKEY_HELP_LINE_IDS = (
    HOTKEY_HELP_TITLE_ID, HOTKEY_HELP_TALLY_ID, HOTKEY_HELP_MATERIALS_ID,
)

# ---- Show/hide hotkeys ----
# Polled passively (key presses are NOT swallowed, so Ctrl+C still copies
# everywhere else). Each combo fires only while Elite has focus. The legacy
# HOTKEY_* names are aliases for the tally combo.
TALLY_HOTKEY_MODIFIER_VK = 0x11   # VK_CONTROL
TALLY_HOTKEY_VK = 0x43            # 'C'
TALLY_HOTKEY_LABEL = "Ctrl+C"     # rebuilt from settings.ini on load
MATERIAL_HOTKEY_MODIFIER_VK = 0x11   # VK_CONTROL
MATERIAL_HOTKEY_VK = 0x4D            # 'M'
MATERIAL_HOTKEY_LABEL = "Ctrl+M"     # toggles the centre materials box
HOTKEY_MODIFIER_VK = TALLY_HOTKEY_MODIFIER_VK
HOTKEY_VK = TALLY_HOTKEY_VK
HOTKEY_LABEL = TALLY_HOTKEY_LABEL
HOTKEY_POLL_MS = 40
GAME_WINDOW_TITLE = "Elite - Dangerous"

# ---- Session state ----
class Tally:
    def __init__(self) -> None:
        self.outstanding_bonds: list = []   # claims not yet handed in
        self.reset()

    def start_timer(self) -> None:
        """Start or resume the timer; ``elapsed`` excludes stored-weapon time."""
        if self.start is None:
            self.start = time.time()

    def pause_timer(self) -> None:
        """Freeze the running time when the weapons are stored."""
        if self.start is not None:
            self.elapsed_before_pause += max(time.time() - self.start, 0.0)
            self.start = None

    @property
    def elapsed(self) -> float:
        running = 0.0 if self.start is None else max(time.time() - self.start, 0.0)
        return self.elapsed_before_pause + running

    def reset(self) -> None:
        self.start = None               # timer starts when weapons are deployed
        self.elapsed_before_pause = 0.0  # accumulated active time across pauses
        self.kills = 0
        self.merits = 0
        self.bounty_credits = 0
        self.bond_credits = 0
        self.bond_kills = 0
        self.bounty_kills = 0
        # Outstanding claims are deliberately NOT cleared by a session reset:
        # they represent vouchers you can still hand in, not session progress.

    @property
    def total(self) -> int:
        return self.bounty_credits + self.bond_credits

    @property
    def unsold_count(self) -> int:
        return len(self.outstanding_bonds)

    @property
    def unsold_credits(self) -> int:
        return sum(self.outstanding_bonds)

    def add_bond(self, reward: int) -> None:
        self.outstanding_bonds.append(int(reward))

    def redeem_vouchers(self, amount: int) -> None:
        """Consume oldest bonds first until the redeemed amount is covered."""
        remaining = int(amount)
        while remaining > 0 and self.outstanding_bonds:
            first = self.outstanding_bonds[0]
            if first <= remaining:
                remaining -= first
                self.outstanding_bonds.pop(0)
            else:
                self.outstanding_bonds[0] -= remaining
                remaining = 0


tally = Tally()
overlay: Optional[Any] = None
status_var: Optional[tk.StringVar] = None
frame: Optional[tk.Frame] = None
_refresh_job: Optional[str] = None
_hotkey_job: Optional[str] = None
_hotkey_was_down = False         # tally combo edge state
visible = False                  # every overlay starts hidden; hotkeys opt in
materials_visible = False
_overlay_warned = False
_mat_hotkey_was_down = False
# Temporary centre box shown when the player enters a ship.
hotkey_help_visible = False
_hotkey_help_until = 0.0
_hotkey_help_job: Optional[str] = None
_startup_time = 0.0              # set by plugin_start3; guards replayed journal entries
_ship_state_seen = False          # first Status.json snapshot is not an "entry"
_was_in_ship = False
_retired_top_left_cleared = False
# name -> {"category": Raw|Manufactured|Encoded, "label": display name, "count": int}
materials: Dict[str, Dict[str, Any]] = {}
# The game writes each FactionKillBond line twice (identical, adjacent), so
# remember the last one and ignore the repeat instead of double-counting.
_last_bond_signature: Optional[tuple] = None

# ---- Session persistence ----
# The tally survives EDMC restarts and plugin reloads; click the status line in
# EDMC to start a fresh session.
TALLY_FILE = "tally.json"


def _tally_path() -> str:
    return os.path.join(PLUGIN_DIR, TALLY_FILE)


def load_tally() -> None:
    tally.reset()
    try:
        with open(_tally_path(), encoding="utf-8") as fh:
            data = json.load(fh)
        tally.elapsed_before_pause = float(data.get("elapsed", 0) or 0)
        if data.get("start") is not None:
            tally.start = float(data["start"])
        tally.kills = int(data.get("kills", 0) or 0)
        tally.merits = int(data.get("merits", 0) or 0)
        tally.bounty_credits = int(data.get("bounty_credits", 0) or 0)
        tally.bond_credits = int(data.get("bond_credits", 0) or 0)
        tally.bond_kills = int(data.get("bond_kills", 0) or 0)
        tally.bounty_kills = int(data.get("bounty_kills", 0) or 0)
        tally.outstanding_bonds = [int(v) for v in data.get("outstanding_bonds", [])]
    except FileNotFoundError:
        pass
    except Exception:
        logger.warning("Could not read %s - starting a fresh tally", TALLY_FILE, exc_info=True)
        tally.reset()


def save_tally() -> None:
    try:
        with open(_tally_path(), "w", encoding="utf-8") as fh:
            json.dump({
                "start": tally.start,
                "elapsed": tally.elapsed_before_pause,
                "kills": tally.kills,
                "merits": tally.merits,
                "bounty_credits": tally.bounty_credits,
                "bond_credits": tally.bond_credits,
                "bond_kills": tally.bond_kills,
                "bounty_kills": tally.bounty_kills,
                "outstanding_bonds": tally.outstanding_bonds,
            }, fh)
    except Exception:
        logger.warning("Could not write %s", TALLY_FILE, exc_info=True)


# ---- Unredeemed claims ----
# Stored separately from the session tally: clicking "reset" starts a new
# combat session but does not erase vouchers you can still hand in. You can
# edit this file by hand to match the in-game Claims screen; amounts are in
# credits, one entry per voucher.
CLAIMS_FILE = "claims.json"


def _claims_path() -> str:
    return os.path.join(PLUGIN_DIR, CLAIMS_FILE)


def load_claims() -> None:
    try:
        with open(_claims_path(), encoding="utf-8") as fh:
            data = json.load(fh)
        tally.outstanding_bonds = [int(v) for v in data.get("vouchers", [])]
    except FileNotFoundError:
        save_claims()   # create the file so it can be edited
    except Exception:
        logger.warning("Could not read %s", CLAIMS_FILE, exc_info=True)


def save_claims() -> None:
    try:
        with open(_claims_path(), "w", encoding="utf-8") as fh:
            json.dump({"vouchers": [int(v) for v in tally.outstanding_bonds]}, fh)
    except Exception:
        logger.warning("Could not write %s", CLAIMS_FILE, exc_info=True)


# ---- Horizons materials ----
# The login Materials event is the authoritative snapshot; collection/crafting
# events adjust it live. Persisted so the centre box has data even if EDMC
# misses the login event, and seeded from the journal on plugin start.
def _materials_path() -> str:
    return os.path.join(PLUGIN_DIR, MATERIALS_FILE)


def _as_count(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _material_snapshot(entry: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Turn a login Materials event into name -> {category, label, count}."""
    updated: Dict[str, Dict[str, Any]] = {}
    for category in ("Raw", "Manufactured", "Encoded"):
        for item in entry.get(category) or []:
            if not isinstance(item, dict):
                continue
            name = item.get("Name")
            if not name:
                continue
            updated[str(name)] = {
                "category": category,
                "label": str(item.get("Name_Localised") or name),
                "count": _as_count(item.get("Count")),
            }
    return updated


def load_materials() -> bool:
    """Load the saved inventory; False when there is no usable saved file."""
    materials.clear()
    try:
        with open(_materials_path(), encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return False
    except Exception:
        logger.warning("Could not read %s", MATERIALS_FILE, exc_info=True)
        return False
    if not isinstance(data, dict):
        return False
    for name, item in data.items():
        if isinstance(item, dict) and name:
            materials[str(name)] = {
                "category": str(item.get("category") or ""),
                "label": str(item.get("label") or name),
                "count": _as_count(item.get("count")),
            }
    return True


def save_materials() -> None:
    try:
        with open(_materials_path(), "w", encoding="utf-8") as fh:
            json.dump(materials, fh)
    except Exception:
        logger.warning("Could not write %s", MATERIALS_FILE, exc_info=True)


def _apply_inventory_delta(inventory: Dict[str, Dict[str, Any]], name: Any, delta: int,
                           category: Optional[str] = None, label: Optional[str] = None) -> bool:
    """Apply a count change in-place; True if the stock actually changed."""
    if not name or not delta:
        return False
    key = str(name)
    item = inventory.get(key)
    if item is None:
        item = {"category": str(category or ""), "label": str(label or key), "count": 0}
        inventory[key] = item
    before = _as_count(item.get("count"))
    item["count"] = max(0, before + int(delta))
    if category:
        item["category"] = str(category)
    if label:
        item["label"] = str(label)
    return item["count"] != before


def read_materials_snapshot(entry: Dict[str, Any]) -> bool:
    """Replace the inventory with a login Materials event; True if changed."""
    updated = _material_snapshot(entry)
    if not updated:
        return False
    global materials
    materials = updated
    save_materials()
    return True


def adjust_material(name: str, delta: int, category: Optional[str] = None,
                    label: Optional[str] = None) -> bool:
    """Apply a live +/- count change; True if the stock actually changed."""
    changed = _apply_inventory_delta(materials, name, delta, category, label)
    if changed:
        save_materials()
    return changed


def _consume_material_lists(inventory: Dict[str, Dict[str, Any]], entry: Dict[str, Any]) -> bool:
    """Consume ingredient lists from crafting/synthesis events."""
    changed = False
    for key in ("Ingredients", "Materials"):
        items = entry.get(key) or []
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            count = _as_count(item.get("Count"))
            if count <= 0:
                continue
            if _apply_inventory_delta(inventory, item.get("Name"), -count,
                                      label=item.get("Name_Localised")):
                changed = True
    return changed


def consume_materials(entry: Dict[str, Any]) -> bool:
    """Apply a crafting event to the live inventory."""
    changed = _consume_material_lists(materials, entry)
    if changed:
        save_materials()
    return changed


def _journal_directory() -> str:
    override = os.environ.get("ED_JOURNAL_DIR")
    if override and os.path.isdir(override):
        return override
    home = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    return os.path.join(home, "Saved Games", "Frontier Developments", "Elite Dangerous")


def refresh_materials_from_journal() -> bool:
    """Seed/refresh the inventory from the newest journal Materials snapshot.

    EDMC normally sends the login Materials event, but if the plugin is loaded
    after that (or the event is missed) the centre box would otherwise stay
    empty. Replaying collected/discarded/crafted changes since the snapshot
    keeps the seeded counts close to the live game state.
    """
    try:
        names = [
            name for name in os.listdir(_journal_directory())
            if name.startswith("Journal.") and name.endswith(".log")
        ]
    except OSError:
        return False

    inventory: Optional[Dict[str, Dict[str, Any]]] = None
    for filename in sorted(names):
        path = os.path.join(_journal_directory(), filename)
        try:
            fh = open(path, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                try:
                    entry = json.loads(line)
                except (TypeError, ValueError):
                    continue
                if not isinstance(entry, dict):
                    continue
                event = entry.get("event")
                if event == "Materials":
                    snapshot = _material_snapshot(entry)
                    if snapshot:
                        inventory = snapshot
                elif inventory is not None:
                    if event in ("MaterialCollected", "MaterialDiscarded"):
                        sign = 1 if event == "MaterialCollected" else -1
                        _apply_inventory_delta(
                            inventory, entry.get("Name"),
                            sign * _as_count(entry.get("Count")),
                            category=entry.get("Category"),
                            label=entry.get("Name_Localised"),
                        )
                    elif event in MATERIAL_CRAFT_EVENTS:
                        _consume_material_lists(inventory, entry)

    if inventory is None:
        return False
    global materials
    materials = inventory
    save_materials()
    return True


# ---- Massacre contract tracking ----
# Kept apart from the session tally so clicking "reset" never loses contract
# progress. Saved to disk because the game does not repeat KillCount on login.
MISSIONS_FILE = "missions.json"
missions: Dict[int, Dict[str, Any]] = {}   # MissionID -> {faction, total, done}


def _missions_path() -> str:
    return os.path.join(PLUGIN_DIR, MISSIONS_FILE)


def load_missions() -> None:
    missions.clear()
    try:
        with open(_missions_path(), encoding="utf-8") as fh:
            for key, val in json.load(fh).items():
                missions[int(key)] = {
                    "faction": str(val.get("faction", "")),
                    "total": int(val.get("total", 0)),
                    "done": int(val.get("done", 0)),
                }
    except FileNotFoundError:
        pass
    except Exception:
        logger.warning("Could not read %s", MISSIONS_FILE, exc_info=True)


def save_missions() -> None:
    try:
        with open(_missions_path(), "w", encoding="utf-8") as fh:
            json.dump({str(k): v for k, v in missions.items()}, fh)
    except Exception:
        logger.warning("Could not write %s", MISSIONS_FILE, exc_info=True)


def mission_lines() -> list:
    """One compact line per active contract faction (no empty slots)."""
    by_faction: Dict[str, Dict[str, int]] = {}
    for m in missions.values():
        left = max(m["total"] - m["done"], 0)
        entry = by_faction.setdefault(m["faction"], {"left": 0, "count": 0})
        entry["left"] = max(entry["left"], left)   # stacked: need the largest remaining
        entry["count"] += 1
    ranked = sorted(by_faction.items(), key=lambda kv: -kv[1]["left"])[:MAX_MISSION_LINES]
    out = []
    for i, (faction, info) in enumerate(ranked):
        left = f"{info['left']} kills left" if info["left"] else "kills done - hand in"
        stack = f" (x{info['count']})" if info["count"] > 1 else ""
        out.append((f"edct-mission{i}", f"Contract: {left}{stack} - {faction}", COLOR_MISSION))
    return out


def contract_summary() -> tuple:
    """Return (active contracts, kills still to do across them).

    Stacked contracts for the same faction share kills, so count each
    faction's largest remaining kill count once, not per contract.
    """
    by_faction_left: Dict[str, int] = {}
    for m in missions.values():
        left = max(m["total"] - m["done"], 0)
        by_faction_left[m["faction"]] = max(by_faction_left.get(m["faction"], 0), left)
    return len(missions), sum(by_faction_left.values())


# ---- settings.ini (hotkeys, monitor size, position) ----
SETTINGS_FILE = "settings.ini"
DEFAULT_SETTINGS = """\
; EDCombatTally settings. Edit and save - changes apply within a few seconds,
; no EDMC restart needed. Bad values fall back to the defaults.
; Each overlay has its own hotkey, background opacity and text opacity. Old
; [hotkey] and [box] entries are still accepted as fallbacks for the tally.

[tally]
; Press modifier + key while Elite is in focus to show/hide the combat tally.
; modifier: ctrl, alt, shift or none
; key: a-z, 0-9, f1-f12, space, tab, insert, delete, home, end, pageup, pagedown
modifier = ctrl
key = c
; Background is black at this opacity: 0 = see-through, 100 = solid.
opacity = 80
; Text opacity: 0 = invisible, 100 = solid.
text_opacity = 60

[materials]
; Independent show/hide combo for the centred materials box.
modifier = ctrl
key = m
; Background is black at this opacity: 0 = see-through, 100 = solid.
opacity = 80
; Text opacity for the materials rows, title, total and hint.
text_opacity = 60
; List materials with fewer than this many units.
low_threshold = 30

[monitor]
; Your monitor resolution in pixels (1080p = 1920x1080, 2K = 2560x1440, 4K = 3840x2160)
width = 2560
height = 1440

[position]
; horizontal: left, center or right      vertical: top, center or bottom
; margin_x / margin_y are in monitor pixels: the distance from the screen edge
; when anchored to an edge, or an offset from the middle (+right / +down)
; when centred on that axis.
horizontal = left
vertical = center
margin_x = 24
margin_y = 0

[box]
; Shared border/layout styling (both panels use these border colours).
; Legacy fallback text opacity when an overlay has no explicit text_opacity.
text_opacity = 60
; Border line colour (#RRGGBB, or 8-digit #AARRGGBB) and thickness.
; #60a05200 is dark orange (#a05200) at ~38% alpha - the overlay only accepts
; whole pixel widths, so 1 is the minimum; the alpha makes it look like a hairline.
; Use "none" to hide the border completely.
border_color = #60a05200
border_thickness = 1
; Box width, vertical space between text rows, and padding inside the box,
; in canvas pixels. Increase width if a line is clipped on the right.
width = 320
line_height = 18
padding = 8

[powerplay]
; Merits needed for the Inara Li Yong-Rui top-10% cutoff (rank ~788 of ~7,875).
; Update this if the leaderboard moves.
top10_merits = 951695
"""

MODIFIER_VKS = {"ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10, "none": 0}
NAMED_KEY_VKS = {
    "space": 0x20, "tab": 0x09, "pageup": 0x21, "pagedown": 0x22, "end": 0x23,
    "home": 0x24, "insert": 0x2D, "delete": 0x2E,
}

MON_W = 2560
MON_H = 1440
ANCHOR_H = "left"
ANCHOR_V = "center"
MARGIN_X = 24
MARGIN_Y = 0
_settings_mtime: Optional[float] = None


def key_to_vk(name: str) -> Optional[int]:
    name = name.strip().lower()
    if len(name) == 1 and "a" <= name <= "z":
        return ord(name.upper())
    if len(name) == 1 and "0" <= name <= "9":
        return ord(name)
    if name.startswith("f") and name[1:].isdigit() and 1 <= int(name[1:]) <= 12:
        return 0x6F + int(name[1:])
    return NAMED_KEY_VKS.get(name)


def hotkey_label(mod: str, key_name: str) -> str:
    """Human-readable form of a configured modifier+key combo."""
    mod_label = {"ctrl": "Ctrl", "control": "Ctrl", "alt": "Alt", "shift": "Shift"}.get(mod, "")
    key_label = key_name.strip()
    if len(key_label) == 1 and key_label.isalpha():
        key_label = key_label.upper()
    elif key_label.lower().startswith("f") and key_label[1:].isdigit():
        key_label = "F" + key_label[1:]
    return f"{mod_label}+{key_label}" if mod_label else key_label


def _settings_path() -> str:
    return os.path.join(PLUGIN_DIR, SETTINGS_FILE)


def ensure_settings_file() -> None:
    """Create settings.ini with defaults on first run so there is a file to edit."""
    if os.path.exists(_settings_path()):
        return
    try:
        with open(_settings_path(), "w", encoding="utf-8") as fh:
            fh.write(DEFAULT_SETTINGS)
    except Exception:
        logger.warning("Could not create %s", SETTINGS_FILE, exc_info=True)


def load_settings() -> None:
    global HOTKEY_MODIFIER_VK, HOTKEY_VK, HOTKEY_LABEL
    global TALLY_HOTKEY_MODIFIER_VK, TALLY_HOTKEY_VK, TALLY_HOTKEY_LABEL
    global MATERIAL_HOTKEY_MODIFIER_VK, MATERIAL_HOTKEY_VK, MATERIAL_HOTKEY_LABEL
    global MON_W, MON_H, ANCHOR_H, ANCHOR_V
    global MARGIN_X, MARGIN_Y, _settings_mtime, BG_BORDER, BORDER_THICKNESS
    global BG_FILL, TALLY_BG_FILL, MATERIALS_BG_FILL
    global LINE_HEIGHT, PANEL_PAD, PANEL_W, TOP10_MERITS
    global TEXT_OPACITY, TALLY_TEXT_OPACITY, MATERIALS_TEXT_OPACITY
    global COLOR_TITLE, COLOR_COMBAT, COLOR_TEXT, COLOR_KILLS, COLOR_MONEY, COLOR_MERITS, COLOR_MISSION, COLOR_HINT
    global TALLY_STRIP_OPACITY, TALLY_STRIP_KILLS, TALLY_STRIP_EARNED, TALLY_STRIP_MERITS
    global COLOR_MATERIAL_LOW, MATERIAL_COLOR_LOW, MATERIAL_COLOR_CRITICAL
    global MATERIAL_COLOR_TITLE, MATERIAL_COLOR_TEXT, MATERIAL_COLOR_MONEY, MATERIAL_COLOR_HINT
    global MATERIAL_LOW, MATERIAL_TITLE_TEXT
    cp = configparser.ConfigParser(interpolation=None)
    user_cp = configparser.ConfigParser(interpolation=None)
    try:
        cp.read_string(DEFAULT_SETTINGS)               # defaults first...
    except Exception:
        logger.warning("Could not load built-in settings defaults", exc_info=True)
    try:
        cp.read(_settings_path(), encoding="utf-8")    # ...then the user's file on top
        user_cp.read(_settings_path(), encoding="utf-8")  # raw file, for legacy fallbacks
    except Exception:
        logger.warning("Could not read %s - using defaults where needed", SETTINGS_FILE, exc_info=True)
    try:
        _settings_mtime = os.path.getmtime(_settings_path())
    except OSError:
        _settings_mtime = None

    def pick(section: str, option: str, default: str) -> str:
        return cp.get(section, option, fallback=default).strip()

    def explicit(section: str, option: str) -> Optional[str]:
        """Value written by the user, ignoring built-in defaults (legacy fallback)."""
        try:
            return user_cp.get(section, option).strip()
        except (configparser.NoSectionError, configparser.NoOptionError):
            return None

    def to_int(section: str, option: str, default: int, minimum: Optional[int] = None) -> int:
        try:
            value = int(pick(section, option, str(default)))
        except ValueError:
            logger.warning("[%s] %s must be a whole number - using %s", section, option, default)
            return default
        if minimum is not None and value < minimum:
            logger.warning("[%s] %s must be at least %s - using %s", section, option, minimum, default)
            return default
        return value

    def read_hotkey(section: str, legacy_section: Optional[str],
                    default_mod: str, default_key: str):
        """Read one overlay's combo, falling back to a legacy section if given."""
        fallback_mod = (explicit(legacy_section, "modifier") or default_mod) if legacy_section else default_mod
        fallback_key = (explicit(legacy_section, "key") or default_key) if legacy_section else default_key
        mod = (explicit(section, "modifier") or fallback_mod).lower()
        if mod not in MODIFIER_VKS:
            logger.warning("[%s] modifier '%s' not recognised - using %s", section, mod, default_mod)
            mod = default_mod
        key_name = explicit(section, "key") or fallback_key
        vk = key_to_vk(key_name)
        if vk is None:
            logger.warning("[%s] key '%s' not recognised - using %s", section, key_name, default_key)
            key_name = default_key
            vk = key_to_vk(default_key)
        return mod, vk, key_name, hotkey_label(mod, key_name)

    tally_mod, tally_vk, _tally_key, tally_label = read_hotkey("tally", "hotkey", "ctrl", "c")
    mat_mod, mat_vk, _mat_key, mat_label = read_hotkey("materials", None, "ctrl", "m")
    TALLY_HOTKEY_MODIFIER_VK = MODIFIER_VKS[tally_mod]
    TALLY_HOTKEY_VK = tally_vk  # type: ignore[assignment]
    TALLY_HOTKEY_LABEL = tally_label
    MATERIAL_HOTKEY_MODIFIER_VK = MODIFIER_VKS[mat_mod]
    MATERIAL_HOTKEY_VK = mat_vk  # type: ignore[assignment]
    MATERIAL_HOTKEY_LABEL = mat_label
    # Legacy aliases kept for callers/tests that still use the old names.
    HOTKEY_MODIFIER_VK = TALLY_HOTKEY_MODIFIER_VK
    HOTKEY_VK = TALLY_HOTKEY_VK
    HOTKEY_LABEL = TALLY_HOTKEY_LABEL

    MON_W = to_int("monitor", "width", 2560, 640)
    MON_H = to_int("monitor", "height", 1440, 480)
    ANCHOR_H = pick("position", "horizontal", "left").lower()
    if ANCHOR_H not in ("left", "center", "right"):
        logger.warning("[position] horizontal must be left, center or right - using left")
        ANCHOR_H = "left"
    ANCHOR_V = pick("position", "vertical", "center").lower()
    if ANCHOR_V not in ("top", "center", "bottom"):
        logger.warning("[position] vertical must be top, center or bottom - using center")
        ANCHOR_V = "center"
    MARGIN_X = to_int("position", "margin_x", 24)
    MARGIN_Y = to_int("position", "margin_y", 0)

    def fill_colour(percent: int) -> str:
        return "#{:02x}000000".format(round(percent * 255 / 100))

    # Old settings files only have [box] opacity; use it as the fallback until
    # each overlay has its own explicit entry.
    legacy_opacity = max(0, min(100, to_int("box", "opacity", 80)))

    def overlay_opacity(section: str) -> int:
        raw = explicit(section, "opacity")
        if raw is None:
            return legacy_opacity
        try:
            value = int(raw)
        except ValueError:
            logger.warning("[%s] opacity must be a whole number - using %s", section, legacy_opacity)
            return legacy_opacity
        if not 0 <= value <= 100:
            logger.warning("[%s] opacity must be 0-100 - using %s", section, legacy_opacity)
            return legacy_opacity
        return value

    TALLY_BG_FILL = fill_colour(overlay_opacity("tally"))
    MATERIALS_BG_FILL = fill_colour(overlay_opacity("materials"))
    BG_FILL = TALLY_BG_FILL

    # Old settings files only have [box] text_opacity; fall back to it until
    # each overlay has its own explicit entry.
    legacy_text_opacity = max(0, min(100, to_int("box", "text_opacity", 60)))

    def overlay_text_opacity(section: str) -> int:
        raw = explicit(section, "text_opacity")
        if raw is None:
            return legacy_text_opacity
        try:
            value = int(raw)
        except ValueError:
            logger.warning("[%s] text_opacity must be a whole number - using %s",
                           section, legacy_text_opacity)
            return legacy_text_opacity
        if not 0 <= value <= 100:
            logger.warning("[%s] text_opacity must be 0-100 - using %s",
                           section, legacy_text_opacity)
            return legacy_text_opacity
        return value

    TALLY_TEXT_OPACITY = overlay_text_opacity("tally")
    MATERIALS_TEXT_OPACITY = overlay_text_opacity("materials")
    TEXT_OPACITY = TALLY_TEXT_OPACITY  # legacy alias

    COLOR_TITLE = _text_colour(BASE_TITLE, TALLY_TEXT_OPACITY)
    COLOR_COMBAT = _text_colour(BASE_COMBAT, TALLY_TEXT_OPACITY)
    COLOR_TEXT = _text_colour(BASE_TEXT, TALLY_TEXT_OPACITY)
    COLOR_KILLS = _text_colour(BASE_KILLS, TALLY_TEXT_OPACITY)
    COLOR_MONEY = _text_colour(BASE_MONEY, TALLY_TEXT_OPACITY)
    COLOR_MERITS = _text_colour(BASE_MERITS, TALLY_TEXT_OPACITY)
    COLOR_MISSION = _text_colour(BASE_MISSION, TALLY_TEXT_OPACITY)
    COLOR_HINT = _text_colour(BASE_HINT, TALLY_TEXT_OPACITY)

    TALLY_STRIP_OPACITY = max(0, round(TALLY_TEXT_OPACITY * 0.28))
    TALLY_STRIP_KILLS = _text_colour(BASE_KILLS, TALLY_STRIP_OPACITY)
    TALLY_STRIP_EARNED = _text_colour(BASE_MONEY, TALLY_STRIP_OPACITY)
    TALLY_STRIP_MERITS = _text_colour(BASE_MERITS, TALLY_STRIP_OPACITY)

    COLOR_MATERIAL_LOW = _text_colour(BASE_MATERIAL_LOW, MATERIALS_TEXT_OPACITY)
    MATERIAL_COLOR_LOW = COLOR_MATERIAL_LOW
    MATERIAL_COLOR_CRITICAL = _text_colour(BASE_KILLS, MATERIALS_TEXT_OPACITY)
    MATERIAL_COLOR_TITLE = _text_colour(BASE_TITLE, MATERIALS_TEXT_OPACITY)
    MATERIAL_COLOR_TEXT = _text_colour(BASE_TEXT, MATERIALS_TEXT_OPACITY)
    MATERIAL_COLOR_MONEY = _text_colour(BASE_MONEY, MATERIALS_TEXT_OPACITY)
    MATERIAL_COLOR_HINT = _text_colour(BASE_HINT, MATERIALS_TEXT_OPACITY)

    border = pick("box", "border_color", "#60a05200").lower()
    if border != "none" and not re.fullmatch(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})", border):
        logger.warning("[box] border_color must be #RRGGBB/#AARRGGBB or none - using #60a05200")
        border = "#60a05200"
    BG_BORDER = border
    BORDER_THICKNESS = to_int("box", "border_thickness", 1, 1)
    PANEL_W = to_int("box", "width", 320, 80)
    LINE_HEIGHT = to_int("box", "line_height", 18, 12)
    PANEL_PAD = to_int("box", "padding", 8, 0)
    TOP10_MERITS = to_int("powerplay", "top10_merits", 951695, 1)
    MATERIAL_LOW = to_int("materials", "low_threshold", 30, 1)
    MATERIAL_TITLE_TEXT = f"HORIZON MATERIALS < {MATERIAL_LOW}"


def maybe_reload_settings() -> None:
    """Pick up edits to settings.ini without restarting EDMC."""
    try:
        mtime = os.path.getmtime(_settings_path())
    except OSError:
        return
    if mtime != _settings_mtime:
        load_settings()
        logger.info("Reloaded %s", SETTINGS_FILE)


def _send_panel(ov: Any, x: int, y: int, w: int, h: int, ttl: int) -> None:
    """Draw the box as a single stroked rect so the overlay keeps it intact."""
    ov.send_shape(BG_ID, "rect", color=BG_BORDER, fill=BG_FILL,
                  x=x, y=y, w=w, h=h, thickness=BORDER_THICKNESS, ttl=ttl)


def _clear_panel(ov: Any) -> None:
    ov.send_shape(BG_ID, "rect", color="none", fill="#00000000",
                  x=0, y=0, w=1, h=1, ttl=1)


def _clear_tally_strip(ov: Any, strip_id: str) -> None:
    ov.send_shape(strip_id, "rect", color="none", fill="#00000000",
                  x=0, y=0, w=1, h=1, ttl=1)


def _clear_tally_strips(ov: Any) -> None:
    """Expire the highlight strips separately from the panel and text."""
    for strip_id in ALL_TALLY_STRIP_IDS:
        _clear_tally_strip(ov, strip_id)


def overlay_scale_mode() -> str:
    """Read EDMCModernOverlay's legacy canvas scale mode (defaults to fill)."""
    path = os.path.join(os.path.dirname(PLUGIN_DIR), "EDMCModernOverlay", "overlay_settings.json")
    try:
        with open(path, encoding="utf-8") as fh:
            mode = str(json.load(fh).get("scale_mode") or "fill").strip().lower()
    except (OSError, TypeError, ValueError):
        return "fill"
    return mode if mode in ("fill", "fit") else "fill"


def overlay_scale() -> float:
    """Scale Modern Overlay applies to legacy canvas coordinates."""
    if overlay_scale_mode() == "fit":
        scale = min(MON_W / CANVAS_W, MON_H / CANVAS_H)
    else:
        scale = max(MON_W / CANVAS_W, MON_H / CANVAS_H)
    return scale if scale > 0 else 1.0


def visible_canvas_size() -> tuple:
    """Size of the part of the 1280x960 legacy canvas that is actually shown.

    In fill mode on a 16:9 monitor the canvas is scaled to 2560x1920, so only
    its top 720 rows are visible. Fit mode shows the whole canvas.
    """
    if overlay_scale_mode() == "fit":
        return float(CANVAS_W), float(CANVAS_H)
    scale = overlay_scale()
    return min(CANVAS_W, MON_W / scale), min(CANVAS_H, MON_H / scale)


def visible_canvas_center() -> tuple:
    """Centre of the visible legacy-canvas region."""
    width, height = visible_canvas_size()
    return width / 2.0, height / 2.0


def panel_geometry(rows: int, max_chars: int = 0, anchor_h: Optional[str] = None,
                   anchor_v: Optional[str] = None, use_margin: bool = True,
                   visible_center: bool = False, line_height: Optional[int] = None):
    """Auto-fit panel (x, y, w, h) for the lines currently being shown.

    Pass anchor_h/anchor_v to override the tally panel's configured corners.
    ``visible_center=True`` centres on the visible overlay area rather than the
    full legacy canvas; ``use_margin=False`` drops the configured centre offset.
    ``line_height`` overrides the configured row pitch (used by the materials box).
    """
    ah = anchor_h or ANCHOR_H
    av = anchor_v or ANCHOR_V
    row_h = LINE_HEIGHT if line_height is None else line_height
    centre_x, centre_y = (
        visible_canvas_center() if visible_center else (CANVAS_W / 2, CANVAS_H / 2)
    )
    mx = MARGIN_X * CANVAS_W / MON_W if use_margin else 0
    my = MARGIN_Y * CANVAS_H / MON_H if use_margin else 0
    # Eurocaps is effectively monospaced; leave one character of slack so the
    # longest line never touches the border. PANEL_W acts as a minimum.
    w = max(PANEL_W, int(max_chars * CHAR_W) + 2 * PANEL_PAD + CHAR_W)
    # Text is rendered ~1.5x larger than shapes by Modern Overlay in fill mode;
    # scale the height so the bottom border sits below the last text row.
    h = int(rows * row_h * TEXT_SCALE) + 2 * PANEL_PAD + 24
    if ah == "left":
        x = mx
    elif ah == "right":
        x = CANVAS_W - w - mx
    else:
        x = centre_x - w / 2 + mx
    if av == "top":
        y = my
    elif av == "bottom":
        y = CANVAS_H - h - my
    else:
        y = centre_y - h / 2 + my
    return int(x), int(y), int(w), int(h)


def centred_text_x(px: float, pw: float, width_units: float) -> int:
    """Canvas x for a text run centred in a shape panel.

    Message positions are legacy canvas units, glyph widths are screen pixels.
    In fill mode rect widths are also screen pixels, so the rect's visual
    centre is ``px + pw/(2*scale)``; in fit mode it is the usual ``px + pw/2``.
    ``width_units`` is the unscaled (screen-pixel) text width.
    """
    scale = overlay_scale()
    half_panel = pw / (2 * scale) if overlay_scale_mode() == "fill" else pw / 2
    x = px + half_panel - width_units / (2 * scale) + CENTRE_FUDGE
    return max(int(px + PANEL_PAD), int(round(x)))


def tally_strip_geometry(px: float, pw: float, text_y: float):
    """Raw rect (x, y, w, h) for a tinted row behind a tally line.

    Like the panel rect, ``pw`` is in screen pixels in fill mode, so the inset
    has to be multiplied by the canvas scale to stay evenly inside the panel.
    """
    fill = overlay_scale_mode() == "fill"
    scale = overlay_scale()
    inset = PANEL_PAD / 2
    x = px + inset
    w = max(1.0, pw - 2 * inset * (scale if fill else 1))
    y = text_y - (2 if fill else 1)
    h = LINE_HEIGHT * (TEXT_SCALE if fill else 1)
    return int(round(x)), int(round(y)), int(round(w)), int(round(h))


# ---- Retired top-left cleanup ----
def _clear_retired_top_left(ov: Any) -> None:
    """Expire ids from the removed radar and scanned-body panel."""
    for sid in RETIRED_SHAPE_IDS:
        ov.send_shape(sid, "circle", color="none", fill="#00000000",
                      x=0, y=0, radius=1, ttl=1)
    for sid in RETIRED_MESSAGE_IDS:
        ov.send_message(sid, "", MATERIAL_COLOR_TEXT, 0, 0, ttl=1, size=TEXT_SIZE)


# ---- Combat rank ----
# EDMC's state["Rank"]["Combat"] is (rank index, progress %). The journal also
# sends standalone Rank / Progress / Promotion events, which are used as a
# fallback when the state dict is unavailable.
COMBAT_RANKS = (
    "Harmless", "Mostly Harmless", "Novice", "Competent", "Expert",
    "Master", "Dangerous", "Deadly", "Elite", "Elite I", "Elite II",
    "Elite III", "Elite IV", "Elite V",
)
combat_rank: Optional[int] = None
combat_progress: Optional[int] = None


def combat_rank_text() -> str:
    """Current combat rank and percentage toward the next one."""
    if combat_rank is None:
        return ""
    rank = int(combat_rank)
    name = COMBAT_RANKS[rank] if 0 <= rank < len(COMBAT_RANKS) else f"Rank {rank}"
    if combat_progress is None:
        return f"Combat: {name}"
    return f"Combat: {name} ({int(combat_progress)}% to next rank)"


def _read_combat_state(state: Dict[str, Any]) -> None:
    """Update rank/progress from EDMC's cumulative state dict, if present."""
    global combat_rank, combat_progress
    ranks = state.get("Rank") if isinstance(state, dict) else None
    value = ranks.get("Combat") if isinstance(ranks, dict) else None
    if value is None:
        return
    try:
        if isinstance(value, (tuple, list)):
            if len(value) >= 1 and value[0] is not None:
                combat_rank = int(value[0])
            if len(value) >= 2 and value[1] is not None:
                combat_progress = max(0, min(100, int(value[1])))
        elif isinstance(value, dict):
            if value.get("rank") is not None:
                combat_rank = int(value["rank"])
            if value.get("progress") is not None:
                combat_progress = max(0, min(100, int(value["progress"])))
        else:
            combat_rank = int(value)
    except (TypeError, ValueError):
        logger.debug("Unrecognised combat rank state: %r", value)


# ---- Powerplay rank progress ----
# Cumulative merits needed per rank: R1 0, R2 2,000, R3 5,000, R4 9,000,
# R5 15,000, then +8,000 per rank. The +8,000 step continues past rank 100
# (verified against in-game journals up to rank 107); the cap is set generously
# above that so the "next rank" line keeps working as ranks increase.
PP_FIRST_RANKS = {1: 0, 2: 2000, 3: 5000, 4: 9000, 5: 15000}
PP_STEP_AFTER_R5 = 8000
PP_MAX_RANK = 250
PP_FILE = "powerplay.json"
# Inara's Li Yong-Rui leaderboard: ~951,695 merits sits at rank ~788 of
# ~7,875 tracked CMDRs, i.e. the top 10% cutoff as of Nov 2026.
TOP10_MERITS = 951_695
pp: Dict[str, Any] = {"rank": None, "merits": None, "power": None}
# Weekly Powerplay cycle: Thursday 07:00 UTC. The weekly total is the lifetime
# merit total minus a baseline captured at the start of the current cycle.
WEEKLY_RESET_WEEKDAY = 3   # Monday=0, so Thursday=3
WEEKLY_RESET_HOUR_UTC = 7
week_started: Optional[float] = None   # UTC epoch of the current cycle's start
week_baseline: Optional[int] = None    # lifetime merits at week_started


def merits_for_rank(rank: int) -> int:
    rank = max(1, min(rank, PP_MAX_RANK))
    if rank in PP_FIRST_RANKS:
        return PP_FIRST_RANKS[rank]
    return PP_FIRST_RANKS[5] + PP_STEP_AFTER_R5 * (rank - 5)


def rank_from_merits(total: int) -> int:
    rank = 1
    while rank < PP_MAX_RANK and merits_for_rank(rank + 1) <= total:
        rank += 1
    return rank


def _pp_path() -> str:
    return os.path.join(PLUGIN_DIR, PP_FILE)


def load_pp() -> None:
    global week_started, week_baseline
    pp["rank"] = pp["merits"] = pp["power"] = None
    week_started = week_baseline = None
    try:
        with open(_pp_path(), encoding="utf-8") as fh:
            data = json.load(fh)
        pp["rank"] = data.get("rank")
        pp["merits"] = data.get("merits")
        pp["power"] = data.get("power")
        try:
            week_started = float(data["week_started"]) if data.get("week_started") is not None else None
        except (TypeError, ValueError):
            week_started = None
        try:
            week_baseline = int(data["week_baseline"]) if data.get("week_baseline") is not None else None
        except (TypeError, ValueError):
            week_baseline = None
    except FileNotFoundError:
        pass
    except Exception:
        logger.warning("Could not read %s", PP_FILE, exc_info=True)
    _maybe_reset_weekly()


def save_pp() -> None:
    try:
        with open(_pp_path(), "w", encoding="utf-8") as fh:
            json.dump({
                **pp,
                "week_started": week_started,
                "week_baseline": week_baseline,
            }, fh)
    except Exception:
        logger.warning("Could not write %s", PP_FILE, exc_info=True)


def _week_start_ts(now: Optional[datetime] = None) -> float:
    """UTC epoch of the most recent Thursday 07:00 weekly reset."""
    now = now or datetime.now(timezone.utc)
    now = now.astimezone(timezone.utc)
    start = now.replace(hour=WEEKLY_RESET_HOUR_UTC, minute=0, second=0, microsecond=0)
    days_back = (start.weekday() - WEEKLY_RESET_WEEKDAY) % 7
    if days_back:
        start -= timedelta(days=days_back)
    elif start > now:
        start -= timedelta(days=7)
    return start.timestamp()


def _maybe_reset_weekly() -> None:
    """Roll the weekly counter over at the Powerplay weekly tick."""
    global week_started, week_baseline
    current = _week_start_ts()
    changed = False
    if week_started is None or week_started < current:
        week_started = current
        week_baseline = int(pp["merits"] or 0)
        changed = True
    elif pp["merits"] is not None and week_baseline is not None and pp["merits"] < week_baseline:
        # Defecting or leaving a Power resets lifetime merits to zero.
        week_baseline = int(pp["merits"])
        changed = True
    if changed:
        save_pp()


def cycle_merits_text() -> str:
    """Merits earned in the current weekly Powerplay cycle."""
    if pp["merits"] is None:
        return ""
    base = int(week_baseline or 0)
    earned = max(int(pp["merits"]) - base, 0)
    return f"Cycle: {earned:,} merits"


def next_rank_text() -> str:
    """Current Powerplay rank and merits to the next one; blank if unpledged."""
    total = pp["merits"]
    if total is None:
        return ""
    rank = pp["rank"] or rank_from_merits(total)
    if rank >= PP_MAX_RANK:
        return f"Rank {rank}: max tracked"
    need = merits_for_rank(rank + 1) - total
    if need <= 0:
        return f"Rank {rank + 1} ready - do a Powerplay action"
    return f"Rank {rank}->{rank + 1}: {need:,} merits"


def top10_text() -> str:
    """Merits still needed for Inara's Li Yong-Rui top-10% cutoff."""
    total = pp["merits"]
    if total is None:
        return ""
    need = TOP10_MERITS - total
    if need <= 0:
        return "Top 10%: reached!"
    return f"Top10: {need:,} to go"


def fmt_credits(value: float) -> str:
    value = float(value)
    if value >= 1_000_000_000:
        return f"{value / 1_000_000_000:.2f}B"
    if value >= 1_000_000:
        return f"{value / 1_000_000:.2f}M"
    if value >= 1_000:
        return f"{value / 1_000:.1f}K"
    return f"{int(value)}"


def fmt_duration(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}"


def _per_hour(value: float) -> float:
    if tally.start is None:
        return 0.0
    hours = max(tally.elapsed / 3600.0, 1 / 60.0)   # rates use at least a 1-minute window
    return value / hours


def lines() -> list:
    """Return (id, text, color) tuples for the overlay."""
    contracts, left = contract_summary()
    result = [
        ("edct-title", "COMBAT TALLY  " + fmt_duration(tally.elapsed), COLOR_TITLE),
        ("edct-combat", combat_rank_text(), COLOR_COMBAT),
        # White text reads cleanly over the tinted strips; the strips keep the
        # original Kills/Earned/Merits colours for quick visual grouping.
        ("edct-kills", f"Kills: {tally.kills}   ({_per_hour(tally.kills):.0f}/hr)", COLOR_TEXT),
        ("edct-total", f"Earned: {fmt_credits(tally.total)} cr   ({fmt_credits(_per_hour(tally.total))}/hr)", COLOR_TEXT),
        ("edct-merits", f"Merits: {tally.merits}   ({_per_hour(tally.merits):.0f}/hr)", COLOR_TEXT),
        ("edct-power", f"Pledged to: {pp['power']}" if pp["power"] else "", COLOR_MERITS),
        ("edct-cycle", cycle_merits_text(), COLOR_MERITS),
        ("edct-nextrank", next_rank_text(), COLOR_MERITS),
        ("edct-top10", top10_text(), COLOR_MERITS),
        ("edct-split", f"Contracts {contracts} | {left} kills left", COLOR_TEXT),
        ("edct-unsold", f"Unsold: {tally.unsold_count} to hand in ({fmt_credits(tally.unsold_credits)} cr)", COLOR_MONEY),
    ] + mission_lines()
    result.append(("edct-hotkey", f"{TALLY_HOTKEY_LABEL} to toggle", COLOR_HINT))
    return [item for item in result if item[1]]   # no blank rows in the panel


# ---- Overlay plumbing ----
def _get_overlay() -> Optional[Any]:
    global overlay, _overlay_warned
    if overlay is not None:
        return overlay
    try:
        # EDMCModernOverlay provides the same client module name as the
        # legacy overlay, so existing plugins keep working.
        from edmcoverlay import Overlay  # type: ignore
        overlay = Overlay()
        _overlay_warned = False
    except Exception:
        if _overlay_warned:
            logger.debug("edmcoverlay still unavailable")
        else:
            logger.warning("Could not import edmcoverlay - is EDMCModernOverlay installed and enabled?", exc_info=True)
            _overlay_warned = True
        overlay = None
    return overlay


def _draw_main(ov: Any, text_lines: list) -> None:
    """Draw the combat tally panel (unchanged layout)."""
    # Panel goes out first so the text is drawn on top of it. Account for
    # the wider title when auto-fitting so centring never clips it.
    max_chars = max(
        (len(t) * (TITLE_CHAR_W if msg_id == "edct-title" else CHAR_W) + CHAR_W - 1) // CHAR_W
        for msg_id, t, _ in text_lines
    )
    px, py, pw, ph = panel_geometry(len(text_lines) + TITLE_SPACER_ROWS, max_chars)
    _send_panel(ov, px, py, pw, ph, TTL)
    shown = {msg_id for msg_id, _, _ in text_lines}
    for line_id, strip_id in TALLY_STRIP_IDS.items():
        if line_id not in shown:
            _clear_tally_strip(ov, strip_id)
    row = 0
    for msg_id, text, color in text_lines:
        text_x = px + PANEL_PAD
        if msg_id == "edct-title":
            text_x = centred_text_x(px, pw, len(text) * TITLE_CHAR_W)
        elif msg_id == "edct-hotkey":
            text_x = centred_text_x(px, pw, len(text) * CHAR_W)
        text_y = py + PANEL_PAD + row * LINE_HEIGHT
        if msg_id in TALLY_STRIP_IDS:
            strip_x, strip_y, strip_w, strip_h = tally_strip_geometry(px, pw, text_y)
            ov.send_shape(
                TALLY_STRIP_IDS[msg_id], "rect", color="none",
                fill=_tally_strip_colour(msg_id),
                x=strip_x, y=strip_y, w=strip_w, h=strip_h,
                thickness=BORDER_THICKNESS, ttl=TTL,
            )
        ov.send_message(
            msg_id,
            text,
            color,
            text_x,
            text_y,
            ttl=TTL,
            size=TITLE_TEXT_SIZE if msg_id == "edct-title" else TEXT_SIZE,
        )
        if msg_id == "edct-title":
            row += 1 + TITLE_SPACER_ROWS   # leave an empty row under the headline
        else:
            row += 1
    for msg_id in ALL_LINE_IDS:
        if msg_id not in shown:
            ov.send_message(msg_id, "", COLOR_TEXT, px, py, ttl=1, size=TEXT_SIZE)


# ---- Centre materials box ----
def material_line_height() -> int:
    """Compact row pitch for the materials list."""
    return max(12, round(LINE_HEIGHT * MATERIAL_LINE_RATIO))


def material_row_limit() -> int:
    """How many material rows fit under the title/total/hint in the overlay."""
    _visible_w, visible_h = visible_canvas_size()
    usable = visible_h - 2 * PANEL_PAD - MATERIAL_TEXT_HEIGHT
    total_rows = int(usable / material_line_height())
    non_rows = 4   # title, its spacer, the total line and the hotkey hint
    return max(1, min(MAX_MATERIAL_LINES, total_rows - non_rows))


def materials_panel_geometry(text_lines: list, max_chars: int):
    """Raw (x, y, w, h) for the centred materials rect.

    Modern Overlay inverse-scales each legacy rect around its own top-left in
    fill mode, so a rect's ``w``/``h`` are effectively screen pixels while its
    ``x``/``y`` are legacy canvas units. Message positions stay canvas units.
    Size and centre the rect in *screen* space, then convert back to the raw
    values the legacy API expects. Fit mode keeps the usual canvas semantics.
    """
    scale = overlay_scale()
    fill = overlay_scale_mode() == "fill"
    row = 0
    for msg_id, _text, _colour in text_lines:
        row += 1 + TITLE_SPACER_ROWS if msg_id == MATERIAL_TITLE_ID else 1
    max_row = max(0, row - 1)
    span = max_row * material_line_height() + MATERIAL_TEXT_HEIGHT + 2 * PANEL_PAD

    if fill:
        w = max(PANEL_W, int(max_chars * CHAR_W + 2 * PANEL_PAD * scale))
        h = int(span * scale)
    else:
        w = max(PANEL_W / scale, int(max_chars * CHAR_W / scale + 2 * PANEL_PAD))
        h = int(span)

    centre_x, centre_y = visible_canvas_center()
    if fill:
        x = centre_x - w / (2 * scale)
        y = centre_y - h / (2 * scale)
    else:
        x = centre_x - w / 2
        y = centre_y - h / 2
    return int(round(x)), int(round(y)), int(w), int(h)


def _material_display_label(name: str, item: Dict[str, Any]) -> str:
    """Prefer the journal's localised name; split camel-case internal names."""
    label = str(item.get("label") or "").strip()
    if label and label.lower() != str(name).lower():
        return label
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(name).replace("_", " "))
    return re.sub(r"\s+", " ", text).strip().title() or str(name)


def material_lines() -> list:
    """Rows for the centred box: low-stock materials plus both totals."""
    low = []
    for name, item in materials.items():
        count = _as_count(item.get("count"))
        if count < MATERIAL_LOW:
            category = str(item.get("category") or "")
            low.append((category, _material_display_label(name, item), count))
    low.sort(key=lambda row: (MATERIAL_CATEGORY_ORDER.get(row[0], 99),
                              row[2], row[1].lower()))

    total_units = sum(row[2] for row in low)
    limit = material_row_limit()
    overflow = 0
    shown = low
    if len(low) > limit:
        shown = low[:max(0, limit - 1)]
        overflow = len(low) - len(shown)

    rows = []
    for i, (category, label, count) in enumerate(shown):
        mark = MATERIAL_CATEGORY_MARK.get(category, "?")
        colour = MATERIAL_COLOR_CRITICAL if count < MATERIAL_CRITICAL else MATERIAL_COLOR_LOW
        rows.append((f"edct-mat{i}", f"{mark}  {label}  {count:>2}", colour))
    if overflow:
        rows.append((f"edct-mat{len(rows)}", f"+{overflow} more under {MATERIAL_LOW}",
                     MATERIAL_COLOR_LOW))
    if not rows:
        rows.append(("edct-mat0", f"None under {MATERIAL_LOW}", MATERIAL_COLOR_TEXT))

    return (
        [(MATERIAL_TITLE_ID, MATERIAL_TITLE_TEXT, MATERIAL_COLOR_TITLE)]
        + rows
        + [
            (MATERIAL_TOTAL_ID, f"Total: {len(low)} types | {total_units} units",
             MATERIAL_COLOR_MONEY),
            (MATERIAL_HINT_ID, f"{MATERIAL_HOTKEY_LABEL} to toggle", MATERIAL_COLOR_HINT),
        ]
    )


def _draw_materials(ov: Any) -> None:
    """Draw the auto-fit, centred materials box."""
    text_lines = material_lines()
    max_chars = max(
        (len(t) * (TITLE_CHAR_W if msg_id == MATERIAL_TITLE_ID else CHAR_W) + CHAR_W - 1) // CHAR_W
        for msg_id, t, _ in text_lines
    )
    px, py, pw, ph = materials_panel_geometry(text_lines, max_chars)
    ov.send_shape(MATERIAL_BG_ID, "rect", color=BG_BORDER, fill=MATERIALS_BG_FILL,
                  x=px, y=py, w=pw, h=ph, thickness=BORDER_THICKNESS, ttl=TTL)
    shown = {msg_id for msg_id, _, _ in text_lines}
    row = 0
    for msg_id, text, color in text_lines:
        text_x = px + PANEL_PAD
        if msg_id in (MATERIAL_TITLE_ID, MATERIAL_HINT_ID):
            per_char = TITLE_CHAR_W if msg_id == MATERIAL_TITLE_ID else CHAR_W
            text_x = centred_text_x(px, pw, len(text) * per_char)
        ov.send_message(
            msg_id, text, color, text_x, py + PANEL_PAD + row * material_line_height(),
            ttl=TTL, size=TITLE_TEXT_SIZE if msg_id == MATERIAL_TITLE_ID else TEXT_SIZE,
        )
        row += 1 + TITLE_SPACER_ROWS if msg_id == MATERIAL_TITLE_ID else 1
    for msg_id in MATERIAL_LINE_IDS:
        if msg_id not in shown:
            ov.send_message(msg_id, "", MATERIAL_COLOR_TEXT, px, py, ttl=1, size=TEXT_SIZE)


def _clear_materials(ov: Any) -> None:
    """Expire only the centre box's ids; never touches the tally panel."""
    ov.send_shape(MATERIAL_BG_ID, "rect", color="none", fill="#00000000",
                  x=0, y=0, w=1, h=1, ttl=1)
    for msg_id in MATERIAL_LINE_IDS:
        ov.send_message(msg_id, "", MATERIAL_COLOR_TEXT, 0, 0, ttl=1, size=TEXT_SIZE)


# ---- Temporary hotkey reminder ----
def hotkey_help_lines() -> list:
    """Rows for the short-lived centre box shown on ship entry."""
    return [
        (HOTKEY_HELP_TITLE_ID, "OVERLAY HOTKEYS", MATERIAL_COLOR_TITLE),
        (HOTKEY_HELP_TALLY_ID, f"{TALLY_HOTKEY_LABEL}  Combat tally", MATERIAL_COLOR_TEXT),
        (HOTKEY_HELP_MATERIALS_ID, f"{MATERIAL_HOTKEY_LABEL}  Materials box", MATERIAL_COLOR_HINT),
    ]


def _draw_hotkey_help(ov: Any) -> None:
    """Draw the temporary, centred hotkey reminder."""
    text_lines = hotkey_help_lines()
    max_chars = max(
        (len(t) * (TITLE_CHAR_W if msg_id == HOTKEY_HELP_TITLE_ID else CHAR_W) + CHAR_W - 1) // CHAR_W
        for msg_id, t, _ in text_lines
    )
    px, py, pw, ph = materials_panel_geometry(text_lines, max_chars)
    ov.send_shape(HOTKEY_HELP_BG_ID, "rect", color=BG_BORDER, fill=MATERIALS_BG_FILL,
                  x=px, y=py, w=pw, h=ph, thickness=BORDER_THICKNESS, ttl=TTL)
    row = 0
    for msg_id, text, color in text_lines:
        text_x = px + PANEL_PAD
        if msg_id == HOTKEY_HELP_TITLE_ID:
            text_x = centred_text_x(px, pw, len(text) * TITLE_CHAR_W)
        ov.send_message(
            msg_id, text, color, text_x, py + PANEL_PAD + row * material_line_height(),
            ttl=TTL, size=TITLE_TEXT_SIZE if msg_id == HOTKEY_HELP_TITLE_ID else TEXT_SIZE,
        )
        row += 1 + TITLE_SPACER_ROWS if msg_id == HOTKEY_HELP_TITLE_ID else 1


def _clear_hotkey_help(ov: Any) -> None:
    """Expire only the temporary reminder's ids."""
    ov.send_shape(HOTKEY_HELP_BG_ID, "rect", color="none", fill="#00000000",
                  x=0, y=0, w=1, h=1, ttl=1)
    for msg_id in HOTKEY_HELP_LINE_IDS:
        ov.send_message(msg_id, "", MATERIAL_COLOR_HINT, 0, 0, ttl=1, size=TEXT_SIZE)


def _journal_event_is_live(entry: Dict[str, Any], window: float = 15.0) -> bool:
    """Ignore journal lines replayed from an old session at EDMC startup."""
    raw = entry.get("timestamp")
    if not raw:
        return False
    try:
        when = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        at = when.timestamp()
        now = time.time()
        # Do not fire for journal lines that predate this plugin start (EDMC
        # replays the current journal when it opens), allowing a little skew.
        if _startup_time and at < _startup_time - 2:
            return False
        return abs(now - at) <= window
    except (TypeError, ValueError, OverflowError):
        return False


def _show_hotkey_help(entry: Optional[Dict[str, Any]] = None) -> None:
    """Show the hotkey reminder for 20 seconds after entering a ship."""
    global hotkey_help_visible, _hotkey_help_until, _hotkey_help_job
    if entry is not None and not _journal_event_is_live(entry):
        return
    if hotkey_help_visible:
        return
    hotkey_help_visible = True
    _hotkey_help_until = time.time() + HOTKEY_HELP_SECONDS
    draw()
    if frame is not None:
        if _hotkey_help_job is not None:
            try:
                frame.after_cancel(_hotkey_help_job)
            except Exception:
                pass
        _hotkey_help_job = frame.after(int(HOTKEY_HELP_SECONDS * 1000), _hide_hotkey_help)


def _hide_hotkey_help() -> None:
    """Hide the temporary reminder and cancel its auto-hide timer."""
    global hotkey_help_visible, _hotkey_help_until, _hotkey_help_job
    if not hotkey_help_visible and _hotkey_help_job is None:
        return
    hotkey_help_visible = False
    _hotkey_help_until = 0.0
    if frame is not None and _hotkey_help_job is not None:
        try:
            frame.after_cancel(_hotkey_help_job)
        except Exception:
            pass
    _hotkey_help_job = None
    _clear_now(_clear_hotkey_help)


def draw() -> None:
    """Push the combat tally panel and the EDMC status line."""
    global _retired_top_left_cleared
    _maybe_reset_weekly()
    text_lines = lines()

    if status_var is not None:
        breakdown = (f"Bounties {tally.bounty_kills} ({fmt_credits(tally.bounty_credits)})"
                     f" | Bonds {tally.bond_kills} ({fmt_credits(tally.bond_credits)})")
        status_var.set(" | ".join([text_lines[1][1], text_lines[2][1], text_lines[3][1], breakdown]))

    ov = _get_overlay()
    if ov is None:
        return
    try:
        if not _retired_top_left_cleared:
            _clear_retired_top_left(ov)
            _retired_top_left_cleared = True
        if visible:
            _draw_main(ov, text_lines)
        else:
            _clear_main(ov)
        if materials_visible:
            _draw_materials(ov)
        else:
            _clear_materials(ov)
        if hotkey_help_visible:
            if time.time() >= _hotkey_help_until:
                _hide_hotkey_help()
            else:
                _draw_hotkey_help(ov)
        else:
            _clear_hotkey_help(ov)
    except Exception:
        # Overlay not running (game closed, etc.) - drop the client and retry later
        logger.debug("Overlay send failed", exc_info=True)
        globals()["overlay"] = None


def _clear_main(ov: Any) -> None:
    px, py, _pw, _ph = panel_geometry(1)
    _clear_panel(ov)
    _clear_tally_strips(ov)
    for msg_id in ALL_LINE_IDS:
        ov.send_message(msg_id, "", COLOR_TEXT, px, py, ttl=1, size=TEXT_SIZE)


def _clear_now(clear_fn) -> None:
    ov = _get_overlay()
    if ov is None:
        return
    try:
        clear_fn(ov)
    except Exception:
        logger.debug("Overlay clear failed", exc_info=True)
        globals()["overlay"] = None


def _clear_all(ov: Any) -> None:
    """Blank all overlays, including the temporary reminder."""
    _clear_main(ov)
    _clear_retired_top_left(ov)
    _clear_materials(ov)
    _clear_hotkey_help(ov)


def clear_overlay() -> None:
    """Blank all our overlay lines straight away."""
    _clear_now(_clear_all)


def toggle_visible() -> None:
    """Show/hide only the combat tally (hotkey from [tally])."""
    global visible
    visible = not visible
    if visible:
        draw()
    else:
        _clear_now(_clear_main)


def toggle_materials() -> None:
    """Show/hide only the centred materials box (hotkey from [materials])."""
    global materials_visible
    materials_visible = not materials_visible
    if materials_visible:
        draw()
    else:
        _clear_now(_clear_materials)


def _game_has_focus() -> bool:
    try:
        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        hwnd = user32.GetForegroundWindow()
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        return GAME_WINDOW_TITLE in buf.value
    except Exception:
        return False


def _poll_hotkey() -> None:
    """Edge-detect both overlay combos without a global hotkey/hook.

    No key is swallowed: copying still works everywhere, and the toggles only
    fire while Elite has focus. Identical combos toggle their overlays together.
    """
    global _hotkey_job, _hotkey_was_down, _mat_hotkey_was_down
    try:
        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        focused = _game_has_focus()

        def combo_down(modifier_vk: int, key_vk: int) -> bool:
            modifier_ok = modifier_vk == 0 or bool(user32.GetAsyncKeyState(modifier_vk) & 0x8000)
            return modifier_ok and bool(user32.GetAsyncKeyState(key_vk) & 0x8000)

        down = combo_down(TALLY_HOTKEY_MODIFIER_VK, TALLY_HOTKEY_VK)
        mat_down = combo_down(MATERIAL_HOTKEY_MODIFIER_VK, MATERIAL_HOTKEY_VK)
        if focused:
            if down and not _hotkey_was_down:
                toggle_visible()
            if mat_down and not _mat_hotkey_was_down:
                toggle_materials()
        # Forget held keys while Elite is unfocused so they cannot fire on return.
        _hotkey_was_down = down if focused else False
        _mat_hotkey_was_down = mat_down if focused else False
    except Exception:
        logger.debug("Hotkey poll failed", exc_info=True)
    if frame is not None:
        _hotkey_job = frame.after(HOTKEY_POLL_MS, _poll_hotkey)


def _refresh_loop() -> None:
    global _refresh_job
    maybe_reload_settings()
    draw()
    if frame is not None:
        _refresh_job = frame.after(REFRESH_SECONDS * 1000, _refresh_loop)


def _reset_clicked(_event=None) -> None:
    tally.reset()
    save_tally()
    save_claims()
    draw()


# ---- EDMC plugin hooks ----
def plugin_start3(plugin_dir: str) -> str:
    global PLUGIN_DIR, _last_bond_signature, _startup_time
    global visible, materials_visible, hotkey_help_visible
    global _hotkey_help_until, _hotkey_help_job, _ship_state_seen, _was_in_ship
    global _retired_top_left_cleared
    PLUGIN_DIR = plugin_dir
    _last_bond_signature = None
    _startup_time = time.time()
    visible = materials_visible = False
    _retired_top_left_cleared = False
    hotkey_help_visible = False
    _hotkey_help_until = 0.0
    _hotkey_help_job = None
    _ship_state_seen = _was_in_ship = False
    ensure_settings_file()
    load_settings()
    load_missions()
    load_pp()
    load_tally()
    load_claims()
    load_materials()
    refresh_materials_from_journal()   # best-effort seed if the login event was missed
    logger.info("EDCombatTally started (%d tracked contract(s))", len(missions))
    return PLUGIN_NAME


def plugin_stop() -> None:
    global _refresh_job
    _hide_hotkey_help()
    save_tally()
    save_claims()
    save_materials()
    try:
        clear_overlay()      # don't leave the panel up for its TTL after EDMC exits
    except Exception:
        logger.debug("Overlay clear on stop failed", exc_info=True)
    if frame is not None and _refresh_job is not None:
        try:
            frame.after_cancel(_refresh_job)
        except Exception:
            pass
    _refresh_job = None
    global _hotkey_job
    if frame is not None and _hotkey_job is not None:
        try:
            frame.after_cancel(_hotkey_job)
        except Exception:
            pass
    _hotkey_job = None
    logger.info("EDCombatTally stopped")


def plugin_app(parent: tk.Frame) -> tk.Frame:
    """Small status line in the main EDMC window. Click it to reset the session."""
    global frame, status_var
    frame = tk.Frame(parent)
    status_var = tk.StringVar(value="Combat tally: waiting for kills")
    label = tk.Label(frame, textvariable=status_var, cursor="hand2")
    label.grid(row=0, column=0, sticky=tk.W)
    label.bind("<Button-1>", _reset_clicked)
    frame.after(1000, _refresh_loop)
    if sys.platform == "win32":
        frame.after(1000, _poll_hotkey)
    return frame


FLAG_HARDPOINTS_DEPLOYED = 1 << 6   # Status.json Flags bit 6
FLAG_IN_MAIN_SHIP = 1 << 24         # Status.json Flags bit 24


def dashboard_entry(cmdr: str, is_beta: bool, entry: Dict[str, Any]) -> None:
    """Called by EDMC whenever Status.json changes."""
    global _ship_state_seen, _was_in_ship
    flags = int(entry.get("Flags") or 0)
    in_ship = bool(flags & FLAG_IN_MAIN_SHIP)
    if not _ship_state_seen:
        # The first snapshot may already be in-ship; that is not a boarding.
        _ship_state_seen = True
        _was_in_ship = in_ship
    else:
        if in_ship and not _was_in_ship:
            _show_hotkey_help()
        _was_in_ship = in_ship
    if flags & FLAG_HARDPOINTS_DEPLOYED:
        if tally.start is None:
            tally.start_timer()
            save_tally()
            draw()
    elif tally.start is not None:
        # Weapons stored: freeze the timer instead of counting menu/docking time.
        tally.pause_timer()
        save_tally()
        draw()


def journal_entry(
    cmdr: str, is_beta: bool, system: str, station: str,
    entry: Dict[str, Any], state: Dict[str, Any],
) -> Optional[str]:
    global _last_bond_signature, combat_rank, combat_progress

    event = entry.get("event")

    # Boarding a ship (including loading straight into one) briefly shows the
    # hotkey reminder. Replayed journal lines from an older session are ignored.
    if event == "Embark" and not bool(entry.get("SRV")):
        _show_hotkey_help(entry)
    elif event == "LoadGame":
        _show_hotkey_help(entry)

    if event == "Shutdown" and _journal_event_is_live(entry):
        # Exiting the game closes the session. Ignore replayed shutdowns from
        # earlier journal parts so opening EDMC does not wipe a saved tally.
        tally.reset()
        save_tally()
        draw()
        return None

    # Roll the week over before applying new merits, so the first merit of the
    # new cycle is not swallowed into the new baseline.
    _maybe_reset_weekly()

    # EDMC's state dict reflects missed StartUp events, so read it on every
    # journal callback; the standalone events are a fallback for older EDMC.
    previous_combat = (combat_rank, combat_progress)
    _read_combat_state(state)
    if event == "Rank" and entry.get("Combat") is not None:
        try:
            combat_rank = int(entry["Combat"])
        except (TypeError, ValueError):
            pass
    elif event == "Progress" and entry.get("Combat") is not None:
        try:
            combat_progress = max(0, min(100, int(entry["Combat"])))
        except (TypeError, ValueError):
            pass
    elif event == "Promotion" and entry.get("Combat") is not None:
        try:
            combat_rank = int(entry["Combat"])
            combat_progress = 0
        except (TypeError, ValueError):
            pass
    if (combat_rank, combat_progress) != previous_combat:
        draw()

    # Horizons materials: login snapshot, then live collection/discarding and
    # synthesis/engineering ingredient use keep the centre box current.
    if event == "Materials":
        if read_materials_snapshot(entry):
            draw()
    elif event == "MaterialCollected":
        if adjust_material(entry.get("Name"), _as_count(entry.get("Count")),
                           category=entry.get("Category"), label=entry.get("Name_Localised")):
            draw()
    elif event == "MaterialDiscarded":
        if adjust_material(entry.get("Name"), -_as_count(entry.get("Count")),
                           category=entry.get("Category"), label=entry.get("Name_Localised")):
            draw()
    elif event in MATERIAL_CRAFT_EVENTS:
        if consume_materials(entry):
            draw()

    if event == "Undocked":
        # Leaving a station starts a fresh combat session. Vouchers, contracts
        # and Powerplay data are deliberately untouched by tally.reset(). The
        # timer waits for the hardpoints to be deployed instead of running while
        # the weapons are stored.
        tally.reset()
        save_tally()
        draw()

    if event == "FactionKillBond":
        # The game writes each bond twice as identical adjacent journal lines.
        # Ignore the repeat so kills and credits are not counted twice.
        signature = (
            entry.get("timestamp"),
            entry.get("Reward"),
            entry.get("AwardingFaction"),
            entry.get("VictimFaction"),
        )
        if signature == _last_bond_signature:
            return None
        _last_bond_signature = signature

    if event in ("Bounty", "FactionKillBond"):
        tally.start_timer()   # fallback if the deploy flag was missed

    # --- Massacre contracts: kills left ---
    if event == "MissionAccepted" and "Massacre" in str(entry.get("Name", "")):
        kill_count = int(entry.get("KillCount", 0) or 0)
        mission_id = entry.get("MissionID")
        if kill_count > 0 and mission_id is not None:
            missions[int(mission_id)] = {
                "faction": str(entry.get("TargetFaction", "") or "unknown faction"),
                "total": kill_count,
                "done": 0,
            }
            save_missions()
            draw()
    elif event in ("MissionCompleted", "MissionFailed", "MissionAbandoned"):
        if missions.pop(int(entry.get("MissionID", -1)), None) is not None:
            save_missions()
            draw()
    elif event == "Missions" and "Active" in entry:
        # Login snapshot: drop contracts that no longer exist. The snapshot
        # usually carries only MissionID/Name/Expires, but some game versions
        # include KillCount/TargetFaction, so restore those when available.
        active_entries = [m for m in entry.get("Active", []) if isinstance(m, dict)]
        active = set()
        for m in active_entries:
            try:
                active.add(int(m.get("MissionID", -1)))
            except (TypeError, ValueError):
                continue
        stale = [mid for mid in missions if mid not in active]
        for mid in stale:
            del missions[mid]
        added = False
        for m in active_entries:
            try:
                mission_id = int(m.get("MissionID", -1))
            except (TypeError, ValueError):
                continue
            if mission_id in missions or "Massacre" not in str(m.get("Name", "")):
                continue
            kill_count = int(m.get("KillCount", 0) or 0)
            if kill_count <= 0:
                continue
            missions[mission_id] = {
                "faction": str(m.get("TargetFaction", "") or "unknown faction"),
                "total": kill_count,
                "done": 0,
            }
            added = True
        if stale or added:
            save_missions()
            draw()
    elif event in ("Bounty", "FactionKillBond"):
        victim = entry.get("VictimFaction")
        hit = False
        for m in missions.values():
            if m["faction"] == victim and m["done"] < m["total"]:
                m["done"] += 1
                hit = True
        if hit:
            save_missions()

    if event == "Bounty":
        # One event per bounty kill; TotalReward already sums shared payouts.
        reward = entry.get("TotalReward")
        if reward is None:
            reward = entry.get("Reward", 0)
        tally.kills += 1
        tally.bounty_kills += 1
        tally.bounty_credits += int(reward or 0)
        tally.add_bond(int(reward or 0))
        save_tally()
        save_claims()
        draw()

    elif event == "PowerplayMerits":
        # Power can be empty on some events; MeritsGained is still valid.
        gained = int(entry.get("MeritsGained", 0) or 0)
        tally.merits += gained
        if entry.get("Power"):
            pp["power"] = entry["Power"]
        if entry.get("TotalMerits") is not None:
            pp["merits"] = int(entry["TotalMerits"])
        elif pp["merits"] is not None:
            # Some events omit the running total; keep it in sync so the
            # weekly counter still works.
            pp["merits"] = int(pp["merits"]) + gained
        save_tally()
        save_pp()
        draw()

    elif event == "Powerplay":
        # Login snapshot: current rank and lifetime merits with your Power.
        if entry.get("Merits") is not None:
            pp["merits"] = int(entry["Merits"])
        if entry.get("Rank") is not None:
            pp["rank"] = int(entry["Rank"])
        if "Power" in entry:
            pp["power"] = entry.get("Power") or None
        save_pp()
        draw()

    elif event == "PowerplayJoin":
        pp["power"] = entry.get("Power") or None
        save_pp()
        draw()

    elif event == "PowerplayRank":
        if entry.get("Rank") is not None:
            pp["rank"] = int(entry["Rank"])
            save_pp()
            draw()

    elif event in ("PowerplayLeave", "PowerplayDefect"):
        pp["rank"] = pp["merits"] = None
        # Defecting moves you to a new Power; leaving clears it.
        pp["power"] = (entry.get("ToPower") or None) if event == "PowerplayDefect" else None
        save_pp()
        draw()

    elif event == "FactionKillBond":
        tally.kills += 1
        tally.bond_kills += 1
        reward = int(entry.get("Reward", 0) or 0)
        tally.bond_credits += reward
        tally.add_bond(reward)
        save_tally()
        save_claims()
        draw()

    elif event == "RedeemVoucher":
        # Vouchers handed in at a station: remove the oldest matching bonds.
        voucher_type = str(entry.get("Type", "")).lower()
        if voucher_type in ("bounty", "combatbond"):
            tally.redeem_vouchers(int(entry.get("Amount", 0) or 0))
            save_tally()
            save_claims()
            draw()

    return None
