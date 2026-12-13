"""decide/config.json: settings of the decision trees, one section per character, e.g.
{"Owenheal": {"second_action": true}}. Read now: second_action (the runner, decide/pairing.py: may this character send
a second action in the same round; missing = no); Owenfrost's water_handoff (decide/trees/handoff.py: may the mage
hand water to Owenheal / Owenlight by trade; missing or anything but true = no; false in the file until the manual
trial in town has passed, docs/trial-water-handoff.md; the receivers have no switch, they answer only the mage's
offers); Owentank heal_reach (the 30 yd heal reach, decide/trees/tank.py) and near_mob_over_far_lock (a mob in melee
reach replaces a far lock the reach holds), both missing = off; Owentank retreat_stuck_to (decide/trees/shared.py
stuck_to_on), missing = off; retreat_rooted, all five (decide/trees/shared.py rooted_on: held in place in a retreat
by a root / stun debuff, no skip, hit back, heal as usual; Supervisor msg_1f58903c6869, off until the user answers,
msg_1d63b9bd5104), missing or anything but true = off; breath_main_above, all five (decide/trees/breath.py
main_above_on: stuck under water while the main breathes in the water above, surface from stage 1 on, "main_up";
Supervisor msg_92a96be42322: behind a switch, default off), missing or anything but true = off; spot_path_check, Owenheal and
Owenfrost (decide/trees/realspots.py path_check: when the trail connectivity filter leaves no point for a retreat walk,
the best dropped one is asked of path_plan, at most once per 10 s per guard; Supervisor msg_3430340156c4 C2: behind a
switch, default off), missing or anything but true = off; far_follow, Owenlight and Owenblade (decide/trees/farfollow.py:
out of combat more than 40 yd from the main and loot+ with nothing waiting, walk to him; wow commander msg_89a4076ab030,
default on), missing or anything but false = on. Re-read when the file
changes (no restart); unreadable: the last good values."""
import json
from pathlib import Path

CONFIG = Path(__file__).with_name("config.json")
_cache = {"key": None, "data": {}}


def of(name, path=CONFIG):
    """This character's settings (a dict, maybe empty)."""
    try:
        st = Path(path).stat()
        key = (str(path), st.st_mtime_ns, st.st_size)
    except OSError:
        return {}
    if key != _cache["key"]:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _cache.update(key=key, data=data)
        except (OSError, ValueError):
            pass  # caught mid-write: the last good values, read again next time
    part = _cache["data"].get(name)
    return dict(part) if isinstance(part, dict) else {}
