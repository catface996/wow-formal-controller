# The tests never read the real data/retreat_force.json (collector.reenter writes it live; a fresh one made 11 retreat
# tests fail, 2026-12-14, wow commander msg_751be39f0a33): every Retreat here starts with a path that does not exist.
import tempfile as _tempfile
from pathlib import Path as _Path

from common import retreat as _retreat

_retreat.FORCE_FILE = _Path(_tempfile.mkdtemp(prefix="retreat-force-")) / "retreat_force.json"
