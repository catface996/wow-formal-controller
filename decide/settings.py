"""decide/config.json: settings of the decision trees, one section per character, e.g.
{"Owenheal": {"second_action": true}}. Read now: second_action (the runner, decide/pairing.py: may this character send
a second action in the same round; missing = no). Re-read when the file changes (no restart); unreadable: the last
good values."""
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
