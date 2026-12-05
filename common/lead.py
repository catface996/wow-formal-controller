"""Stage 2: who is the main (主力), from the basic indicators (pure).

User rule 2026-12-04: the tank is the first main; when it is dead the paladin, then the rogue; when all three are
dead there is no main. Dead means read with hp 0 (state dead or ghost). An unreadable member (timeout, world
loading) is not known to be dead: it stays eligible for hold_s seconds after it was last seen alive, so one failed
read does not hand the main to the next member and back."""


def lead_states(members, order, last_alive, now, hold_s):
    """members: name -> basic indicators. -> [{"name", "state", "eligible"}] in lead order.
    state: alive / dead / ghost / unreadable / missing."""
    out = []
    for name in order:
        ind = members.get(name)
        state = ind["state"] if isinstance(ind, dict) else "missing"
        if state == "alive":
            ok = True
        elif state == "unreadable":
            t = last_alive.get(name)
            ok = t is not None and now - t <= hold_s
        else:
            ok = False
        out.append({"name": name, "state": state, "eligible": ok})
    return out


def pick_main(states):
    return next((s["name"] for s in states if s["eligible"]), None)
