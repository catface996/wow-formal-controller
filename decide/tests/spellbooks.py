"""Real spellbooks of the five characters (read from the game on 2026-12-04, level 22), for the offline tests.
Only the fields the executor uses: id, name, rank, cost, range, cooldown_ms (cost in the server's units: rage x10)."""


def _book(rows):
    return {"spells": [{"id": i, "name": n, "rank": r, "cost": c, "range": rg, "cooldown_ms": cd}
                       for i, n, r, c, rg, cd in rows]}


WARRIOR = _book([
    (6603, "Attack", "", 0, 0, 0), (5242, "Battle Shout", "Rank 2", 100, 0, 0), (676, "Disarm", "", 200, 5, 60000),
    (7384, "Overpower", "Rank 1", 50, 5, 5000), (2457, "Battle Stance", "", 0, 0, 1000),
    (71, "Defensive Stance", "", 0, 0, 1000), (72, "Shield Bash", "Rank 1", 100, 5, 12000),
    (100, "Charge", "Rank 1", 0, 25, 15000), (285, "Heroic Strike", "Rank 3", 150, 5, 0),
    (355, "Taunt", "", 0, 5, 10000), (694, "Mocking Blow", "Rank 1", 100, 5, 120000),
    (1160, "Demoralizing Shout", "Rank 1", 100, 0, 0), (1715, "Hamstring", "Rank 1", 100, 5, 0),
    (2565, "Shield Block", "", 100, 0, 5000), (6546, "Rend", "Rank 2", 100, 5, 0),
    (8198, "Thunder Clap", "Rank 2", 200, 0, 4000), (6572, "Revenge", "Rank 1", 50, 5, 5000),
    (2687, "Bloodrage", "", 0, 0, 60000), (7386, "Sunder Armor", "Rank 1", 150, 5, 0),
])

PALADIN = _book([
    (1152, "Purify", "", 0, 30, 0), (853, "Hammer of Justice", "Rank 1", 30, 10, 60000),
    (5573, "Divine Protection", "Rank 2", 35, 0, 300000), (633, "Lay on Hands", "Rank 1", 0, 40, 3600000),
    (20162, "Seal of the Crusader", "Rank 2", 40, 0, 0), (10290, "Devotion Aura", "Rank 2", 0, 0, 0),
    (647, "Holy Light", "Rank 3", 110, 40, 0), (639, "Holy Light", "Rank 2", 60, 40, 0),
    (635, "Holy Light", "Rank 1", 35, 40, 0), (1022, "Blessing of Protection", "Rank 1", 25, 30, 300000),
    (20288, "Seal of Righteousness", "Rank 3", 60, 0, 0), (20287, "Seal of Righteousness", "Rank 2", 40, 0, 0),
    (21084, "Seal of Righteousness", "Rank 1", 20, 0, 0), (19742, "Blessing of Wisdom", "Rank 1", 30, 30, 0),
    (7294, "Retribution Aura", "Rank 1", 0, 0, 0), (19740, "Blessing of Might", "Rank 1", 20, 30, 0),
    (19834, "Blessing of Might", "Rank 2", 30, 30, 0), (20271, "Judgement", "", 0, 10, 10000),
    (1044, "Blessing of Freedom", "", 0, 30, 20000), (25780, "Righteous Fury", "", 0, 0, 0),
    (6603, "Attack", "", 0, 0, 0),
])

ROGUE = _book([
    (1758, "Sinister Strike", "Rank 3", 45, 5, 0), (1766, "Kick", "Rank 1", 25, 5, 10000),
    (5171, "Slice and Dice", "Rank 1", 25, 100, 0), (2983, "Sprint", "Rank 1", 0, 0, 300000),
    (8647, "Expose Armor", "Rank 1", 25, 5, 0), (5277, "Evasion", "", 0, 0, 300000),
    (703, "Garrote", "Rank 1", 50, 5, 0), (1777, "Gouge", "Rank 2", 45, 5, 10000),
    (6770, "Sap", "Rank 1", 65, 5, 0), (1966, "Feint", "Rank 1", 20, 5, 10000),
    (1784, "Stealth", "Rank 1", 0, 0, 10000), (2589, "Backstab", "Rank 2", 60, 5, 0),
    (6761, "Eviscerate", "Rank 3", 35, 5, 0), (6603, "Attack", "", 0, 0, 0),
    (408, "Kidney Shot", "Rank 1", 25, 5, 20000),   # learnt 2026-12-11 (level 30): the interrupt's second spell
])
