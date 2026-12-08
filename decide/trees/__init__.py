"""One decision tree per character. Add rules in the character's own file, highest priority first."""
from . import healer, mage, paladin, rogue, tank

TREES = {
    "Owentank": tank.TREE,
    "Owenlight": paladin.TREE,
    "Owenheal": healer.TREE,
    "Owenfrost": mage.TREE,
    "Owenblade": rogue.TREE,
}

# (ctx, spellbook entry) -> cast seconds, for the trees with spells that have a cast bar: whether a second action in
# the same round would break it (decide/pairing.py; the others cast instants only, plus pairing.BAR_NAMES)
CAST_TIME = {
    "Owenheal": lambda c, e: healer.cast_time(e, c),
    "Owenfrost": lambda c, e: mage.cast_time(c, e),
    "Owenlight": lambda c, e: paladin.cast_time(c, e),   # Holy Light / Flash of Light (emergency heal, 2026-12-08)
}
