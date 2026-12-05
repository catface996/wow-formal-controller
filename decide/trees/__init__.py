"""One decision tree per character. Add rules in the character's own file, highest priority first."""
from . import healer, mage, paladin, rogue, tank

TREES = {
    "Owentank": tank.TREE,
    "Owenlight": paladin.TREE,
    "Owenheal": healer.TREE,
    "Owenfrost": mage.TREE,
    "Owenblade": rogue.TREE,
}
