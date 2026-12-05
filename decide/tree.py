"""Decision tree engine. One pass over a character's tree gives AT MOST ONE action (user rule 2026-12-04: "一次决策
过程，不过有多个动作，只会有一个").

A tree is nodes in priority order, highest first:
  Rule(name, when, then)    when(ctx) truthy -> then(ctx) gives one action (a dict with "do"), HOLD (this pass
                            decides: no action, and nothing below is asked), or None (after all nothing to do
                            here: the pass goes on)
  Group(name, *children, when=None, prepare=None)
                            when(ctx) falsy: the whole group is skipped; prepare(ctx) runs first on every pass that
                            reaches the group (bookkeeping); then its children in order, the first that decides wins
The first decision ends the pass: the nodes after it are not even evaluated. A node that raises is skipped (it is
listed in the result's errors) and the pass goes on with the next one: one bad rule must not stop a character."""
import time


class _Hold:
    def __repr__(self):
        return "HOLD"


HOLD = _Hold()   # a leaf that means 【不动】: decide "no action" and stop the pass


def _err(errors, path, e):
    errors.append({"node": path, "error": f"{type(e).__name__}: {str(e)[:160]}"})


class Rule:
    def __init__(self, name, when, then):
        self.name, self.when, self.then = name, when, then

    def pick(self, ctx, path, errors):
        if not self.when(ctx):
            return None
        action = self.then(ctx)
        if action is None:
            return None
        if action is HOLD:
            return HOLD, path
        if not isinstance(action, dict) or not action.get("do"):
            raise TypeError(f"an action is a dict with 'do', got {action!r:.80}")
        return action, path


class Group:
    def __init__(self, name, *children, when=None, prepare=None):
        self.name, self.children, self.when, self.prepare = name, list(children), when, prepare

    def pick(self, ctx, path, errors):
        if self.when is not None and not self.when(ctx):
            return None
        if self.prepare is not None:
            try:
                self.prepare(ctx)
            except Exception as e:  # noqa: BLE001
                _err(errors, f"{path}:prepare", e)
        for child in self.children:
            p = f"{path}/{child.name}"
            try:
                got = child.pick(ctx, p, errors)
            except Exception as e:  # noqa: BLE001
                _err(errors, p, e)
                continue
            if got is not None:
                return got
        return None


def decide(tree, ctx):
    """-> {"action": the one action or None, "by": path of the node that decided (also for HOLD), "errors": [...],
    "ms"}"""
    t0 = time.perf_counter()
    errors = []
    try:
        got = tree.pick(ctx, tree.name, errors)
    except Exception as e:  # noqa: BLE001  the root itself raised
        _err(errors, tree.name, e)
        got = None
    action, by = got if got else (None, None)
    if action is HOLD:
        action = None
    return {"action": dict(action) if action else None, "by": by, "errors": errors,
            "ms": round((time.perf_counter() - t0) * 1000, 2)}
