"""Execution: each character's guard process carries out the ONE action its decision tree chose (user 2026-12-04:
"每个角色都有决策树对应的后台进程，由这个后台进程来执行").

Only these actions exist; anything else is refused without a call, so a tree can never reach another game tool:
  {"do": "cast", "spell": name or id, "target": id?, "target_pos": [x, y, z]?,
   "fallback": [{"spell", "target"?, "target_pos"?}, ...]?, "makes": [item name, ...]?}
  {"do": "attack", "target": id}      {"do": "stop_attack"}
  {"do": "move", "pos": [x, y, z]}
  {"do": "follow", "target": id}      {"do": "stop_follow"}
  {"do": "use_item", "item": name or id, "fallback": [{"item"}, ...]?}   (a potion on itself, 2026-12-05)
  {"do": "trade_open", "target": member id}    {"do": "trade_offer", "partner": member id, "item": item id, "count"?}
  {"do": "trade_accept_if", "expect": {"partner", "partner_name"?, "give": [...], "get": [...]}}
  {"do": "trade_cancel", "partner": member id}      (the water hand-off, 2026-12-08: TRADE below)
Besides the actions, one read-only query: path_plan (Executor.path_plan, asked through ctx.path_plan by
decide/trees/realspots.py's fallback only, behind the switch spot_path_check; rate-limited and cached, PATH_* below).
A cast that makes items (the mage's Conjure Water, 2026-12-08): "makes" names them; once the server accepts it, their
"not in the bags" back-off below is over (the water is there after the cast bar), so the drink that follows is not
held back by an earlier refusal.

Use an item with fallback (the mana potion, user 2026-12-05 "增加使用法力药水的逻辑"): the guard tries the first item,
then each fallback, until the server takes one. Refused as not ready (the potions' shared cooldown) -> that item off
ITEM_COOLDOWN_S and no other item this round; a transport error ends the chain; not in the bags ("you don't have that
item in your bags") -> that item off ITEM_ABSENT_S, twice as long each such refusal in a row, at most
ITEM_ABSENT_MAX_S, until it is used once (2026-12-08); casting something (why "busy", the cast's A1) -> like the global
cooldown: that item off GCD_WAIT_S (free again next round) and no other item this round (each would be refused so);
the server busy (A4) -> nothing marked, the next item is tried; its school locked out (A3, if the server ever says so
for an item's spell) -> that item off the reported ms like a spell, the next is tried
(review-skill-fallback-batch1-20261211 item 1: these three used to lock the item ITEM_MISSING_S, 5 min); any other
refusal (level too low) -> that item off ITEM_MISSING_S; the next one is tried. ctx.item_ready() tells the tree.

Cast with fallback (user rule 2026-12-03): one cast action carries its spells in priority order; the guard tries
the first, then each fallback, until the server accepts one. A failure marks that spell unavailable for a while,
and ctx.ready() tells the tree, so it never keeps pressing a spell that is cooling down:
  global cooldown     -> "not ready" less than GCD_S (2.6 s, measured) after the server last accepted a cast of this guard, or
                         on a spell without a cooldown of its own: GCD_WAIT_S (0.5 s: free again on the next round),
                         and no other spell this round (every other spell fails the same way now). The server
                         answers the global cooldown with the same text as a real cooldown (infra review item 3):
                         Taunt, Kick, Hammer of Justice are no longer locked for 5-15 s by it. A reply that names it
                         ("ERR on the global cooldown (598 ms left)", the server's newer text) is the global cooldown
                         whatever the timing: 2026-12-08 14:17:04 Owenlight's self save (Divine Protection, then Lay on
                         Hands) was refused so with no accepted cast of the guard for 11 s (another hand had cast), both
                         were locked 15 s as their own cooldowns and it died at 14:17:09; the paladin's loh_t took the
                         refusal for Lay on Hands' hour too.
                         The same spell refused so twice in a row (within GCD_STUCK_WINDOW_S, no accepted cast
                         between) with its "ms left" down by less than half the time that passed (that time counted
                         up to GCD_STUCK_CAP_S, 1 s): the time is not running down, so that spell waits GCD_STUCK_S and the NEXT spell is tried in the same round
                         (why "gcd_stuck"; Supervisor 2026-12-08 msg_42073a05bf80 after Owenheal's shield was refused
                         "1426 / 1429 / 1428 / 1423 ms left" 4 rounds in a row at 18:45:05-07 while it died).
                         A refusal naming the global cooldown WITH its "ms left" (not judged stuck) holds every spell
                         of this guard that long (at most GCD_HOLD_MAX_S; Supervisor 2026-12-08 msg_3802a0a2cb2e:
                         "回复带 'global cooldown (N ms left)' 时整轮等 N ms 再出手，不撞"): the trees read it from the
                         result (shared.learn_common sets memory gcd_until, so shared.gcd is true and the cast rules
                         wait the whole round, msg_4588656a789f); the chain also skips every spell until
                         gcd_hold_until as a backstop. ready() is not changed by it (a rule that reads "not ready"
                         as "cooling, do something else" must not take another branch, review-gcd-hold item 2).
  cooldown            -> "not ready" later than that on a spell with its own cooldown: if this guard cast it and its
                         cooldown should be about over, 1 s (the server's runs a little longer); else half that
                         cooldown, 2-15 s
  not enough power    -> 3 s
  range / sight / facing / invalid target -> not marked (the target is the problem), the next spell is tried. After
                         "no line of sight" or an invalid / dead target ("invalid target", "no such target", "target is
                         dead", "no target", "already dead": detail sight / invalid, SAME_TARGET_DETAILS) on target X
                         the rest of the chain aimed at the SAME X is skipped without a call (skip "same_target",
                         "after": the detail; Supervisor msg_01d4ec619ba4 A2: on 2026-12-11 none of the 1057 spells
                         sent at the same target after a sight refusal landed, review-skill-fallback-batch1-20261211;
                         each call ~60 ms); a fallback with another target, a ground point or no target (a range-0
                         spell, on itself) is still tried.
                         The skip entry keeps its "target": shared.learn_common counts a skip after sight as a sight
                         failure on him, so the trees' los_fails stay what they were when every spell was sent.
                         "out of range" is not in it: a longer-reaching spell may work. Facing as before.
  type-restricted     -> "invalid target for that spell" to a spell its skill file flags "type_restricted" (Polymorph,
                         Exorcism ...; decide/skills.py) at target X (Supervisor msg_dd11195372cd option B): the spell
                         is not sent at X again (skip "invalid_on", "by": "id"), after such refusals on
                         INVALID_NAME_AFTER mobs of one name at no mob of that name ("by": "name"; the name is looked up
                         in the next round's living mobs, see_mobs, so a mob that had just died is not counted: the
                         mage's no-sheep learning), and the chain goes ON this round, the same X included (the tried
                         entry carries "marked": "type"; the trees' filters read the same mark: ctx.usable_on). Every
                         other spell keeps the same-target skip above: this server answers "invalid target for that
                         spell" for a mob that just died too (all 225 such refusals on 2026-12-11, none "already dead";
                         none of the 105 spells sent at the same target after one landed), and learning by name for
                         every spell would have banned 47 of the 50 (spell, name) pairs that reached 2 mobs that day,
                         damage spells on mobs that were dead (review-skill-fallback-batch1-20261211). Only that text:
                         "no such target", "already dead" ... keep the skip for flagged spells too.
  casting             -> the character is casting something ({'casting': {..., 'left_ms': N, 'name': ...}, 'code':
                         'spell_in_progress'}: its own bar, an item, another hand's cast) -> why "busy" (Supervisor
                         msg_01d4ec619ba4 A1): every other spell fails the same way now, so the chain ends there and
                         NO spell is marked (as "other" it locked each 2 s: the mage's 4 nukes 00:01:22 and 10 rounds
                         with nothing ready after the bar). With its "left_ms" (the tried entry carries it) every spell
                         of this guard waits that long, at most GCD_HOLD_MAX_S, like the reported global cooldown: the
                         trees through shared.learn_common (memory gcd_until / gcd_kept), the chain's backstop here
                         (gcd_hold_until, skip "not_ready" with hold "busy"); ready() is not changed by it.
  school locked out   -> "that spell's school is locked out by an interrupt (N ms left)" -> why "school": that spell
                         off N ms (at most SCHOOL_LOCK_MAX_S; no N: OTHER_WAIT_S), the next spell is tried (another
                         school may go: the mage's fire locked, Frostbolt cast 5 of 5 today). msg_01d4ec619ba4 A3: 2 s
                         let a 5-6 s lock put the fire spells first again 2 s later. The chain's later spells of the
                         same school (the skill file's "school": the spellbook has none) are skipped without a call
                         and locked as long (skip "school"; each would be refused so: review-skill-fallback-batch1-
                         20261211 item 4); a spell whose school the file does not name is tried as before.
  server busy         -> {'code': 'server_busy', ...}: the server did not run it -> why "server_busy": nothing marked
                         (not the spell's fault), the next spell is tried (msg_01d4ec619ba4 A4; 2 of 2 today went)
  transport           -> the call itself failed (timeout, dropped connection: infra review item 5). The server may
                         have run it, so the whole chain ends here: no spell marked, no next spell on a new session,
                         result why "transport"; the tree decides again on the next round's data.
  anything else       -> 2 s (also "needs combo points": the rogue's tree then counts 0 points on that mob)
An accepted cast ("OK queued") only means the server took it; whether it landed shows in the next rounds' data. A failure
the server reports later in `events` ("cast failed: <spell> (<reason>)", read by the guard after its own accepted casts:
decide/castwatch.py) takes back the marks the acceptance set (cancel_cast: cast_ok_t, the own-cooldown mark; an
interrupted cast bar keeps cast_ok_t). The events read's timeout keeps the session (read_events).

The guard reads the spellbook once at start (names -> ids; retried every 5 s while it is empty, e.g. out of the
world), again at most once a minute when a tree names a spell it does not know (a new spell after a level), and
every BOOK_FORCE_S (10 min) anyway, so a new rank of a known spell (Heal Rank 2) is used without a restart.

TRADE (the water hand-off, docs/design-water-handoff-20261208.md; Supervisor msg_91887208d47a "同意加开交易/放物品/核对后
接受/取消四个动作，收方核对规则照你写的"): four actions, each reads the trade window first (one trade_status call inside the
action, like a cast's fallback chain: never a poll of the guard's own) and touches only the trade it expects:
  trade_open       a party member only (party_ids, from collector/config.json): in a trade with him already -> with
                   "join" (the receiver: the mage's interact opened it for both) nothing sent (open "already"),
                   without (the giver starting: someone else opened it, review-water-handoff-20261208 item 4) not
                   ours (why "busy"); in a trade with someone else -> nothing (why "busy"); else interact with him
  trade_offer      the window is open with that partner, nothing on his side, nothing of ours in it yet ->
                   trade_offer_item (count: the stack is split into a free slot first; none: the whole stack)
  trade_accept_if  decide/trade.py check: our partner and exactly what was agreed -> trade_accept (not again when ours
                   already shows accepted); our partner but not what was agreed -> trade_cancel (why "declined", the
                   reasons); not in a trade (why "closed"), someone else's or unreadable (why "busy" / "status") ->
                   nothing touched
  trade_cancel     our partner -> trade_cancel; not in a trade -> nothing to do (ok); someone else's -> nothing
A transport error on any call ends the action there (why "transport"). A dry run sends nothing, trade_status included."""
import json
import re
import time
from pathlib import Path

from collector import mcp
from . import trade as trade_mod

COOLDOWN_MIN_S, COOLDOWN_MAX_S = 2.0, 15.0
# "not ready" this soon after an accepted cast is the global cooldown. Measured on this server (fix-round review,
# 2026-12-04): the GCD often lasts about 2 s; 1.8-2.2 s after an accepted cast 29 of 137 casts were refused "not
# ready", after 2.6 s none of 81. 1.5 s classed those as the spell's own cooldown and locked Lay on Hands, Blessing of
# Protection, Hammer of Justice, Desperate Prayer for 15 s.
GCD_S = 2.6
# a spell refused for the global cooldown waits this long. Live 2026-12-06 (09:37-11:38): no cast was refused 2.5 s or
# more after the last accepted one, and the next round comes ~1 s after the refusal (>= 2.9 s after that cast); with
# 1.0 s the round-to-round jitter (0.9-1.1 s) hid the spell for that round in half the healer's and paladin's
# refusals (Renew on Owentank 87 % refused 11:35:24, skipped 11:35:25, cast 11:35:26).
GCD_WAIT_S = 0.5
# the same spell refused for the global cooldown twice in a row within GCD_STUCK_WINDOW_S, its "ms left" down by less
# than half the time between, counted up to GCD_STUCK_CAP_S (not running down): that spell off GCD_STUCK_S and the next spell tried in the same round
# (Supervisor 2026-12-08 msg_42073a05bf80, for every caster)
GCD_STUCK_WINDOW_S = 3.0
GCD_STUCK_CAP_S = 1.0  # the time between two refusals counts up to this much (half of it: the "not running down" line)
GCD_STUCK_S = 1.5      # review-gcd-stuck item 1: 3 s hid the shield the server took again 17:49:06.96 (Owenheal at
                       # 9 %); shorter than the window, so the next refusal while it still sticks counts as stuck again
GCD_HOLD_MAX_S = 2.0   # a reported "ms left" holds every spell at most this long (a bad reading never stalls longer)
# a refusal with this little of the global cooldown left: wait it out (+ the pad) and send the same spell once more in
# this round (wow commander 2026-12-12 msg_5daf3a17b6bb: the rogue's 0.8 s guard GCD at one round a second, 47 of 308
# casts refused with <= 200 ms left, median 61 ms; each cost a round, ~1 s)
GCD_RETRY_MS = 200
GCD_RETRY_PAD_MS = 30
_GCD_LEFT = re.compile(r"global cooldown \((\d+)\s*ms left\)", re.IGNORECASE)
# the reply while the character casts something (Supervisor msg_01d4ec619ba4 A1): "cast: {'casting': {'channel': False,
# 'left_ms': 1112, 'name': 'Frostbolt', 'spell_id': 837}, 'code': 'spell_in_progress', ...}" (the 2026-12-11 logs)
_CASTING = re.compile(r"spell_in_progress|['\"]casting['\"]\s*:", re.IGNORECASE)
_LEFT_MS = re.compile(r"left_ms['\"]?\s*[:=]\s*(\d+)", re.IGNORECASE)
# "cast: ERR that spell's school is locked out by an interrupt (5037 ms left)" (A3)
_SCHOOL_LEFT = re.compile(r"school is locked[^(]*\((\d+)\s*ms left\)", re.IGNORECASE)
SCHOOL_LOCK_MAX_S = 10.0   # a reported school lock-out holds that spell at most this long (1.12's longest: Counterspell 10 s)
# a refusal for these on target X: the rest of the chain aimed at X is skipped (A2); "range" and "facing" are not
SAME_TARGET_DETAILS = ("sight", "invalid")
# "cast: ERR invalid target for that spell": to a type-restricted spell (skill file "type_restricted") the mob's kind,
# not a mob that just died (Supervisor msg_dd11195372cd option B); the other "invalid" texts are not
_TYPE_REFUSAL = re.compile(r"invalid target", re.IGNORECASE)
INVALID_NAME_AFTER = 2   # a type-restricted spell refused so on this many mobs of one name: no mob of that name
                         # (mage.NO_SHEEP_NAME_AFTER: one refusal alone may be a mob that died just then)
GCD_SPELL_S = 1.5        # a spell cooldown longer than the global one is marked when the spell is cast
COOLDOWN_PAD_S = 0.3     # a spell's own cooldown is timed this much longer (the server's starts as the cast lands)
COOLDOWN_END_S = 1.0     # "not ready" on a spell whose own cooldown this guard timed (it cast it): nearly over
POWER_WAIT_S = 3.0
OTHER_WAIT_S = 2.0
ITEM_MISSING_S = 300.0   # an item the server would not use for another reason (level too low): not tried again so soon
# an item the server says is not in the bags: off this long, twice as long each such refusal in a row, at most the max;
# an accepted use resets it, a guard restart forgets it. 2026-12-08 (skills audit H7): the healer has no mana potion,
# 100 of its 108 use_item tries in 4.5 days were "you don't have that item in your bags", one lost round each time
# (every fight at <= 30 % mana once the 5 min ITEM_MISSING_S had run out)
ITEM_ABSENT_S, ITEM_ABSENT_MAX_S = 600.0, 3600.0
_ITEM_ABSENT = re.compile(r"don'?t have|do not have|not in (?:your )?bags?|no such item", re.IGNORECASE)
ITEM_COOLDOWN_S = 30.0   # an item refused as not ready (potions share a 2 min cooldown): look again this much later
BOOK_RETRY_S = 5.0       # spellbook empty or unread: try again after this long
BOOK_REFRESH_S = 60.0    # a spell name the book does not know: read the book again, at most this often
BOOK_FORCE_S = 600.0     # read the book again this often anyway (new ranks after a level)
STOP_FOLLOW_TIMEOUT_S = 1.5   # the stop_follow a guard sends when it exits
EVENTS_TIMEOUT_S = 1.0        # an events read (decide/castwatch.py; = castwatch.EVENTS_TIMEOUT_S)
# path_plan, the one read-only query a tree may ask (decide/trees/realspots.py path_check, behind the switch
# spot_path_check, Supervisor msg_3430340156c4 C2): the round waits for the answer, so at most one call per
# PATH_EVERY_S per guard, an answer kept PATH_CACHE_S for that point while the character stands within PATH_FROM_YD of
# where it asked (the route is planned from where it stands); a failed call is not kept.
# PATH_TIMEOUT_S is the socket timeout of each socket operation of the tools/call (collector/mcp.py: connect, TLS
# handshake, each send, each read), not a bound on the whole call (review-spot-trail-cd-20261211 item 3). A server
# that does not answer: TimeoutError after ~1 s. Each operation slow but under its limit, the waits add up: on the
# kept connection send + read ~2 s; when it is reopened first (idle IDLE_REOPEN_S 4 s or longer, closed by the
# server) connect + handshake + send + read ~4 s, ~5 s with the one resend after a failed send on a kept connection;
# when the guard has no session (an earlier call failed and dropped it) the new session's initialize and notification
# come first at the client's own mcp.TIMEOUT_S 2.5 s per operation (set before this timeout applies): ~15 s more.
# The DNS lookup and a server that trickles bytes are not bounded at all (as for every call).
PATH_EVERY_S = 10.0
PATH_CACHE_S = 60.0
PATH_FROM_YD = 3.0
PATH_TIMEOUT_S = 1.0          # per socket operation (above), not per call
PATH_CACHE_MAX = 64


def _target(a):
    t = a.get("target")
    if not isinstance(t, (str, int)) or isinstance(t, bool) or str(t) == "":
        raise ValueError("needs a target id")
    return {"target": str(t)}


def _xyz(p, what="pos"):
    if (not isinstance(p, (list, tuple)) or len(p) != 3
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in p)):
        raise ValueError(f"{what} must be [x, y, z]")
    return [float(v) for v in p]


def _move(a):
    x, y, z = _xyz(a.get("pos"))
    return {"x": x, "y": y, "z": z}


SIMPLE = {  # do -> (game tool, arguments from the action)
    "attack": ("attack", _target),
    "stop_attack": ("stop_attack", lambda a: {}),
    "move": ("move_to", _move),
    "follow": ("follow", _target),
    "stop_follow": ("stop_follow", lambda a: {}),
    "unstuck": ("unstuck", lambda a: {}),   # stuck under water (decide/trees/breath.py, wow commander 2026-12-12)
    # aboard with the breath bar draining (under the hull, a deck flag that stayed on): off it first, then surface
    # (decide/trees/breath.py aboard_leave; wow commander 2026-12-13 msg_368187ba1c48 / msg_617efcead327)
    "leave_transport": ("leave_transport", lambda a: {}),
}
TRADE = ("trade_open", "trade_offer", "trade_accept_if", "trade_cancel")
MANUAL_HELD = ("move", "follow")   # what the operator's manual hold keeps the guard from sending (decide/manual.py)
ACTIONS = ("cast", "use_item") + tuple(SIMPLE) + TRADE


def classify(err):
    """-> (why, detail): why is busy (casting something) / server_busy / school (its school locked out) / gcd (the reply
    names the global cooldown) / cooldown / power / target / other. The casting reply is looked at first: it names the
    spell being cast, and a name like Bloodrage or Mana Shield would read as power below."""
    txt = str(err).lower()
    if _CASTING.search(txt):
        return "busy", None
    if "server_busy" in txt or "server busy" in txt:
        return "server_busy", None
    if "school is locked" in txt:
        return "school", None
    if "global cooldown" in txt:      # the server names it: never the spell's own cooldown (2026-12-08 14:17)
        return "gcd", None
    if "cooldown" in txt or "not ready" in txt:
        return "cooldown", None
    if "power" in txt or "mana" in txt or "rage" in txt or "energy" in txt:
        return "power", None
    if "sight" in txt:
        return "target", "sight"
    if "range" in txt:
        return "target", "range"
    if "facing" in txt:
        return "target", "facing"
    if "invalid target" in txt or "no such target" in txt or "target is dead" in txt or "no target" in txt \
            or "already dead" in txt:   # "ERR target is already dead": the target, not the spell (was "other": 2 s)
        return "target", "invalid"
    return "other", None


def _rank(s):
    m = re.search(r"(\d+)", str(s.get("rank") or ""))
    return int(m.group(1)) if m else 0


def _ms(pattern, reply):
    """The milliseconds a refusal reports (the first group of `pattern`), or None."""
    m = pattern.search(str(reply))
    return int(m.group(1)) if m else None


def _short(v, n=160):
    s = v if isinstance(v, str) else str(v)
    return s if len(s) <= n else s[:n] + "..."


def _timed_out(e):
    """A call that timed out (the answer did not come in time: socket.timeout = TimeoutError, or urllib's URLError
    around one) rather than a broken connection or a bad answer."""
    return isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError)


class Executor:
    def __init__(self, server, client_factory=None, clock=time.time, dry_run=False, mcp_config=mcp.DEFAULT_CONFIG,
                 party_ids=(), sleep=time.sleep):
        self.server = server
        # the party's member ids (collector/config.json members): the only players a trade action may involve; none
        # given: every trade action is refused
        self.party_ids = {trade_mod.gid(i) for i in party_ids or ()} - {None}
        self.client_factory = client_factory or (lambda s: mcp.Client(s, mcp_config))
        self.clock, self.dry_run, self.sleep = clock, dry_run, sleep
        self.client = None
        # the operator's manual hold (decide/manual.py, wow commander 2026-12-12 msg_35ffffe5fa6c): while its file says
        # so, this guard sends no move / follow (the operator walks the character) and stops its follow once
        self.manual_path = None
        self.manual_stopped = None   # the hold ("until") the stop_follow was sent for
        self.spells = {}        # name -> the highest rank the book lists: {id, name, rank, cost, power, range, cooldown_ms}
        self.by_id = {}         # spell id -> its entry, every rank
        self.all_ranks = {}     # name -> every rank, lowest first
        self.unavailable = {}   # spell name -> until
        self.allowed = None     # names the skill file enables (decide/skills); None: every spell is allowed
        # the skill file's "type_restricted" spells (an "invalid target" refusal is the mob's kind) and "school"s,
        # set like allowed (decide/__main__.py); empty: every "invalid target" skips the same target, no school skip
        self.type_restricted = set()
        self.schools = {}
        self.invalid_on = {}    # type-restricted spell -> {mob id: when it was refused "invalid target" on it}
        self.invalid_names = {}  # type-restricted spell -> {mob name: {ids of such mobs refused so}}
        self.invalid_pending = []  # (spell, mob id) refused so since the last see_mobs: their names not looked up yet
        self.mob_names = {}     # mob id -> name of this round's living mobs (see_mobs)
        self._book_t = None     # last spellbook read tried
        self._book_ok_t = None  # last spellbook read that listed spells
        self.book_news = []     # spells (name rank) a later read found that the one before did not: logged by the guard
        self.cast_ok_t = None   # when the server last accepted a cast of this guard (the global cooldown runs from it)
        self.cast_at = {}       # spell name -> when this guard's cast of it was accepted (its own cooldown runs)
        self.gcd_seen = {}      # spell name -> (when, ms left) of its last refusal naming the global cooldown
        self.gcd_hold_until = 0.0   # the server said "global cooldown (N ms left)": no spell before this (ready)
        self.hold_why = "gcd"       # ... or that it is casting something for N ms more ("busy", A1): which set it
        self.item_absent = {}   # bag item -> "not in the bags" refusals in a row (ITEM_ABSENT_S doubles with it)
        self.last_accept = None  # the last accepted cast: what it set and what was there before (cancel_cast)
        self.path_t = None      # when path_plan was last called (PATH_EVERY_S)
        self.path_cache = {}    # rounded point -> {"t", "from", "answer"} (PATH_CACHE_S, PATH_FROM_YD)

    # ---- game calls --------------------------------------------------------------------------------------------
    def _call(self, tool, args=None, timeout=None, keep_on_timeout=False):
        """-> (ok, reply or error text, transport). transport is True when the call itself failed (timeout, dropped
        connection, no session) rather than the tool refusing: the server may or may not have run it. The client
        is then dropped (its session ended in the background) and a new one is opened on the next call;
        keep_on_timeout (the events read): a timeout keeps the client and its session (the client closed the
        connection the late answer would come on and opens a new one for the next call, collector/mcp.py keep-alive;
        the session is not broken by a late answer). A timeout set here applies to that one call's socket."""
        try:
            if self.client is None:
                self.client = self.client_factory(self.server)
            client = self.client
            if timeout is not None and hasattr(client, "timeout"):
                old, client.timeout = client.timeout, timeout
                try:
                    return True, client.call(tool, **(args or {})), False
                finally:
                    client.timeout = old
            return True, client.call(tool, **(args or {})), False
        except mcp.ToolError as e:
            return False, str(e), False
        except Exception as e:  # noqa: BLE001
            if not (keep_on_timeout and _timed_out(e)):
                if self.client is not None:
                    mcp.discard(self.client)
                self.client = None
            return False, f"{type(e).__name__}: {str(e)[:160]}", True

    def load_spellbook(self, force=False):
        """Read the spellbook while it is still empty (every BOOK_RETRY_S at most), when forced (a spell name it
        does not know) or every BOOK_FORCE_S anyway (a new rank after a level); a book already read is read again
        at most every BOOK_REFRESH_S. -> how many spells are known."""
        now = self.clock()
        if self.spells:
            due = force or self._book_ok_t is None or now - self._book_ok_t >= BOOK_FORCE_S
            if not due or (self._book_t is not None and now - self._book_t < BOOK_REFRESH_S):
                return len(self.spells)
        elif self._book_t is not None and now - self._book_t < BOOK_RETRY_S:
            return 0
        self._book_t = now
        ok, book, _ = self._call("spellbook")
        if ok and isinstance(book, dict):
            ranks = {}
            for s in book.get("spells") or []:
                if isinstance(s, dict) and s.get("name") and isinstance(s.get("id"), int):
                    ranks.setdefault(s["name"], []).append(s)
            if ranks:
                old = set(self.by_id)
                self.all_ranks = {n: sorted(rs, key=_rank) for n, rs in ranks.items()}
                self.spells = {n: rs[-1] for n, rs in self.all_ranks.items()}
                self.by_id = {s["id"]: s for rs in self.all_ranks.values() for s in rs}
                self._book_ok_t = now
                if old:
                    self.book_news += [f"{s['name']} {s.get('rank') or ''}".strip()
                                       for i, s in self.by_id.items() if i not in old]
        return len(self.spells)

    # ---- what the tree may ask ---------------------------------------------------------------------------------
    def spell(self, name_or_id):
        if isinstance(name_or_id, int) and not isinstance(name_or_id, bool):
            return self.by_id.get(name_or_id)
        return self.spells.get(name_or_id)

    def ranks(self, name):
        return list(self.all_ranks.get(name) or [])

    def ready(self, name_or_id, now=None):
        """True when the character knows this spell, its skill file enables it and no failure marked it unavailable."""
        s = self.spell(name_or_id)
        now = self.clock() if now is None else now
        return bool(s) and self.enabled(s["name"]) and self.unavailable.get(s["name"], 0.0) <= now

    def enabled(self, name):
        return self.allowed is None or name in self.allowed

    def item_ready(self, item, now=None):
        """No recent refusal marked this bag item (by name or id) off (ITEM_MISSING_S / ITEM_COOLDOWN_S)."""
        now = self.clock() if now is None else now
        return self.unavailable.get(f"item:{item}", 0.0) <= now

    # ---- type-restricted spells: "invalid target" is the mob's kind (Supervisor msg_dd11195372cd option B) -------------
    def see_mobs(self, mobs):
        """Each round the tree runs, before it decides (decide/runner.py): this round's living mobs (the record lists
        living units only, shared.drop_dead). The refusals since the last call are looked up here once: a mob still
        here counts for its name (INVALID_NAME_AFTER), one gone (it had just died, or is out of sight) does not; its
        id stays marked either way. The names are kept for usable_on this round."""
        names = {str(x["id"]): x["name"] for x in mobs or () if isinstance(x, dict) and x.get("id") and x.get("name")}
        for spell, mid in self.invalid_pending:
            if mid in names:
                self.invalid_names.setdefault(spell, {}).setdefault(names[mid], set()).add(mid)
        self.invalid_pending = []
        self.mob_names = names

    def usable_on(self, name_or_id, target):
        """False when this spell is type-restricted and the server called `target` (a mob id) an invalid target for
        it, or INVALID_NAME_AFTER mobs of its name (this round's name, see_mobs); else True."""
        s = self.spell(name_or_id)
        name = s["name"] if s else str(name_or_id)
        return self.usable_why(name, target) is None

    def usable_why(self, name, target):
        """-> None, or "id" / "name": why this type-restricted spell is not sent at `target`."""
        if name not in self.type_restricted or target is None:
            return None
        tid = str(target)
        if tid in self.invalid_on.get(name, {}):
            return "id"
        nm = self.mob_names.get(tid)
        if nm and len(self.invalid_names.get(name, {}).get(nm, ())) >= INVALID_NAME_AFTER:
            return "name"
        return None

    def book(self):
        """Every spellbook entry read (all ranks), for comparing with the skill file."""
        return [s for rs in self.all_ranks.values() for s in rs]

    # ---- the one action ----------------------------------------------------------------------------------------
    def execute(self, action):
        """Carry out one action. -> {"ok": True / False / None (dry run), "tool", "args", "reply" or "error",
        "tried" (casts), "ms"}"""
        t0 = time.perf_counter()
        do = action.get("do") if isinstance(action, dict) else None
        held = self.manual_until() if do in MANUAL_HELD else None
        if held:
            res = {"ok": False, "tool": SIMPLE[do][0], "why": "manual",
                   "error": f"manual hold until {time.strftime('%H:%M:%S', time.gmtime(held))}Z: the operator moves it"}
            if self.manual_stopped != held and not self.dry_run:
                self.manual_stopped = held       # its server follow would walk it back to the main: stop it once
                ok, reply, _t = self._call("stop_follow", {})
                res["stop_follow"] = "ok" if ok else _short(reply, 80)
            res["ms"] = round((time.perf_counter() - t0) * 1000)
            return res
        try:
            if do == "cast":
                res = self._cast(action)
            elif do == "use_item":
                res = self._use_item(action)
            elif do in TRADE:
                res = getattr(self, "_" + do)(action)
            elif do in SIMPLE:
                tool, build = SIMPLE[do]
                args = build(action)
                if self.dry_run:
                    res = {"ok": None, "dry_run": True, "tool": tool, "args": args}
                else:
                    ok, reply, transport = self._call(tool, args)
                    res = {"ok": ok, "tool": tool, "args": args, ("reply" if ok else "error"): _short(reply)}
                    if transport:
                        res["why"] = "transport"
            else:
                res = {"ok": False, "error": f"unknown action {do!r}: only {', '.join(ACTIONS)}"}
        except ValueError as e:
            res = {"ok": False, "error": f"bad {do} action: {e}"}
        res["ms"] = round((time.perf_counter() - t0) * 1000)
        return res

    def manual_until(self):
        """The operator's manual hold on this character: its "until" (epoch s) while it lasts, else None (no file, a
        bad one, or over)."""
        if self.manual_path is None:
            return None
        try:
            d = json.loads(Path(self.manual_path).read_text(encoding="utf-8"))
            until = float(d.get("until"))
        except (OSError, ValueError, TypeError, AttributeError):
            return None
        return until if until > time.time() else None

    def _gcd_stuck(self, name, reply, now):
        """A refusal of `name` naming the global cooldown: is it the second in a row (GCD_STUCK_WINDOW_S, no accepted
        cast between) whose ms left went down by less than half the time that passed (counted up to GCD_STUCK_CAP_S)?
        Keeps gcd_seen. A reply
        without the ms left is never stuck (nothing to compare)."""
        m = _GCD_LEFT.search(str(reply))
        left = int(m.group(1)) if m else None
        prev = self.gcd_seen.get(name)
        self.gcd_seen[name] = (now, left)
        if left is None or prev is None or prev[1] is None or now - prev[0] > GCD_STUCK_WINDOW_S:
            return False
        # half the time between, counted up to GCD_STUCK_CAP_S: after a stuck lock the next try comes ~2 s later and
        # a GCD that just started running again (1323 -> 772 ms in 1.91 s) would read as stuck (follow-up item 1)
        return prev[1] - left < min(now - prev[0], GCD_STUCK_CAP_S) * 1000.0 / 2

    def _hold(self, now, secs, why):
        """Every spell of this guard waits until now + secs (at most GCD_HOLD_MAX_S): the server reported the global
        cooldown's or its cast bar's time left. Keeps the later of this and a hold already set, and which set it."""
        until = now + min(secs, GCD_HOLD_MAX_S)
        if until > self.gcd_hold_until:
            self.gcd_hold_until, self.hold_why = until, why

    def _cast(self, action):
        options = [action] + [o for o in action.get("fallback") or [] if isinstance(o, dict)]
        tried = []
        refused_on = {}   # target id -> sight / invalid: what the server said of a spell on it this round (A2)
        locked = {}       # school -> until: a school this round's refusal said is locked out (A3, review item 4)
        retried = False   # one GCD_RETRY_MS retry a round
        for opt in options:
            if self.spell(opt.get("spell")) is None:
                self.load_spellbook(force=True)  # maybe a spell learnt since the book was read
            s = self.spell(opt.get("spell"))
            name = s["name"] if s else str(opt.get("spell"))
            if s is None:
                tried.append({"spell": name, "skip": "unknown"})
                continue
            if not self.enabled(name):
                tried.append({"spell": name, "skip": "disabled"})  # enabled: false in the skill file
                continue
            now = self.clock()
            if not self.ready(name, now) or self.gcd_hold_until > now:  # the hold: a backstop, the trees wait
                until = max(self.unavailable.get(name, 0.0), self.gcd_hold_until)
                tried.append({"spell": name, "skip": "not_ready", "for_s": round(until - now, 1),
                              **({"hold": self.hold_why} if self.gcd_hold_until > now else {})})
                continue
            args = {"spell": s["id"]}
            if opt.get("target_pos") is not None:
                args["target_pos"] = _xyz(opt["target_pos"], "target_pos")
            elif opt.get("target") is not None and (s.get("range") or 0) > 0:
                args.update(_target(opt))  # a self-centred spell (range 0) takes no target
            if args.get("target") in refused_on:
                # A2: out of sight / not a valid target for the spell before it: the same target fails the same way;
                # one with another target, a ground point or none (on itself) is still tried. The entry keeps the
                # target: the trees count a skip after sight as a sight failure on him (shared.learn_common "los")
                tried.append({"spell": name, "skip": "same_target", "after": refused_on[args["target"]],
                              "target": opt.get("target")})
                continue
            marked = self.usable_why(name, args.get("target"))
            if marked:   # a type-restricted spell the server called this mob (its kind) an invalid target for (option B)
                tried.append({"spell": name, "skip": "invalid_on", "by": marked, "target": opt.get("target")})
                continue
            school = self.schools.get(name)
            if school in locked:   # its school was reported locked out this round: refused so too, locked as long
                self.unavailable[name] = max(self.unavailable.get(name, 0.0), locked[school])
                tried.append({"spell": name, "skip": "school", "school": school,
                              "for_s": round(locked[school] - now, 1)})
                continue
            if self.dry_run:
                tried.append({"spell": name, "dry_run": True})
                return {"ok": None, "dry_run": True, "tool": "cast", "args": args, "tried": tried}
            ok, reply, transport = self._call("cast", args)
            if not ok and not transport and not retried and classify(reply)[0] == "gcd":
                left = _ms(_GCD_LEFT, reply)
                if left is not None and left <= GCD_RETRY_MS:
                    # nearly over: wait it out and send it again now, not a round later (GCD_RETRY_MS)
                    retried = True
                    tried.append({"spell": name, "ok": False, "why": "gcd_retry", "left_ms": left,
                                  "error": _short(reply, 120)})
                    self.sleep((left + GCD_RETRY_PAD_MS) / 1000.0)
                    now = self.clock()
                    ok, reply, transport = self._call("cast", args)
            own_cd = float(s.get("cooldown_ms") or 0) / 1000.0
            if ok:
                before = {"ok_before": self.cast_ok_t, "at_before": self.cast_at.get(name),
                          "cd_before": self.unavailable.get(name)}
                self.cast_ok_t = self.clock()
                self.cast_at[name] = now
                self.gcd_seen.clear()     # a cast went through: the global cooldown moves again
                cd_until = None
                if own_cd > GCD_SPELL_S:  # cast: its own cooldown runs now (Desperate Prayer 10 min, the shield 4 s)
                    # + COOLDOWN_PAD_S: the server's runs from the cast landing, not from the send (wow commander
                    # 2026-12-13 msg_07bace904e5d: Fire Blast 8 s sent 7.95 s after the last, "spell not ready", 4 times)
                    cd_until = self.unavailable[name] = now + own_cd + COOLDOWN_PAD_S
                # what this acceptance set, so a failure the server reports later (events) can take it back
                self.last_accept = {"spell": name, "ok_t": self.cast_ok_t, "at": now, "cd_until": cd_until, **before}
                for item in opt.get("makes") or ():  # a conjure (Conjure Water): those items are in the bags again
                    self.unavailable.pop(f"item:{item}", None)
                    self.item_absent.pop(item, None)
                tried.append({"spell": name, "id": s["id"], "ok": True})
                return {"ok": True, "tool": "cast", "args": args, "spell": name, "spell_id": s["id"],
                        "reply": _short(reply), "tried": tried}
            if transport:  # the server may have taken it: no next spell on a new session, nothing marked
                self.cast_ok_t = self.clock()  # ... but its global cooldown may be running: "not ready" next is the GCD
                self.gcd_seen.clear()          # ... and a fresh one would not be "stuck" (review-gcd-stuck item 3)
                tried.append({"spell": name, "ok": False, "why": "transport", "error": _short(reply, 120)})
                return {"ok": False, "tool": "cast", "args": args, "why": "transport",
                        "error": f"transport: {_short(reply, 120)}", "tried": tried}
            why, detail = classify(reply)
            if why == "busy":
                # casting something (A1): every spell fails the same way now; none is marked, the chain ends, and with
                # the time left every spell waits that long (the trees: learn_common reads "left_ms")
                left = _ms(_LEFT_MS, reply)
                if left is not None:
                    self._hold(now, left / 1000.0, "busy")
                tried.append({"spell": name, "ok": False, "why": "busy", **({"left_ms": left} if left is not None else {}),
                              "error": _short(reply, 120)})
                break
            if why == "gcd" and self._gcd_stuck(name, reply, now):
                # the same spell refused for the global cooldown again and its time left did not go down
                # (Supervisor 2026-12-08 msg_42073a05bf80: 18:45:05-07 Owenheal's shield 4 times "1426 / 1429 / 1428 /
                # 1423 ms left" while it died): this spell waits GCD_STUCK_S, the next spell is tried this round
                self.unavailable[name] = now + GCD_STUCK_S
                tried.append({"spell": name, "ok": False, "why": "gcd_stuck", "error": _short(reply, 120)})
                continue
            if why == "gcd" or (why == "cooldown" and (own_cd == 0 or (self.cast_ok_t is not None
                                                                      and now - self.cast_ok_t < GCD_S))):
                # the global cooldown: every other spell fails the same way now
                self.unavailable[name] = now + GCD_WAIT_S
                left = _ms(_GCD_LEFT, reply) if why == "gcd" else None
                if left is not None:  # the server says how long: every spell waits that long (msg_3802a0a2cb2e)
                    self._hold(now, left / 1000.0, "gcd")
                tried.append({"spell": name, "ok": False, "why": "gcd", "error": _short(reply, 120)})
                break
            extra = {}
            if why == "cooldown":
                timed = self.cast_at.get(name)
                if timed is not None and now - timed < own_cd + COOLDOWN_END_S + GCD_S:
                    # its own cooldown, which this guard timed from its cast: the server's runs a little longer
                    # (Taunt, Fire Blast refused just after their time): nearly over, not half the cooldown again
                    self.unavailable[name] = now + COOLDOWN_END_S
                else:  # its own cooldown (cast by somebody else's hand, before a restart ...)
                    self.unavailable[name] = now + min(COOLDOWN_MAX_S, max(COOLDOWN_MIN_S, own_cd / 2))
            elif why == "power":
                self.unavailable[name] = now + POWER_WAIT_S
            elif why == "school":  # A3: off as long as the server says (another school may go now)
                left = _ms(_SCHOOL_LEFT, reply)
                lock = min(left / 1000.0, SCHOOL_LOCK_MAX_S) if left is not None else OTHER_WAIT_S
                self.unavailable[name] = now + lock
                if school:   # the skill file names it: the chain's other spells of that school are skipped (above)
                    locked[school] = now + lock
                extra = {"lock_s": round(lock, 1)}
            elif why == "other":
                self.unavailable[name] = now + OTHER_WAIT_S
            # server_busy (A4): the server did not run it, nothing is marked; the next spell is tried
            if why == "target" and detail == "invalid" and name in self.type_restricted \
                    and args.get("target") is not None and _TYPE_REFUSAL.search(str(reply)):
                # option B (Supervisor msg_dd11195372cd): to a type-restricted spell "invalid target" is the mob's kind:
                # not at this mob again, by its name after INVALID_NAME_AFTER of them (see_mobs), and the chain goes on,
                # the same target included (another spell may hit it: Frostbolt on the golem Polymorph cannot change)
                self.invalid_on.setdefault(name, {})[args["target"]] = now
                self.invalid_pending.append((name, args["target"]))
                extra = {"marked": "type"}
            elif why == "target" and detail in SAME_TARGET_DETAILS and args.get("target") is not None:
                refused_on[args["target"]] = detail
            tried.append({"spell": name, "ok": False, "why": why, "detail": detail,
                          "target": opt.get("target"), **extra, "error": _short(reply, 120)})
        return {"ok": False, "tool": "cast", "error": "no spell was cast", "tried": tried}

    def _use_item(self, action):
        """use_item with fallback: the first item the server takes, on itself. -> like a cast's result, "tried" with
        {"item", "ok", "why", "error"} (why: gcd / busy / server_busy / school / cooldown / absent / transport / other;
        skip not_ready)."""
        options = [action] + [o for o in action.get("fallback") or [] if isinstance(o, dict)]
        tried = []
        for opt in options:
            item = opt.get("item")
            if item is None or isinstance(item, bool) or not isinstance(item, (str, int)):
                raise ValueError(f"item {item!r}")
            now = self.clock()
            if not self.item_ready(item, now):
                tried.append({"item": item, "skip": "not_ready",
                              "for_s": round(self.unavailable[f"item:{item}"] - now, 1)})
                continue
            args = {"item": item}
            if self.dry_run:
                tried.append({"item": item, "dry_run": True})
                return {"ok": None, "dry_run": True, "tool": "use_item", "args": args, "tried": tried}
            ok, reply, transport = self._call("use_item", args)
            if ok:
                self.item_absent.pop(item, None)
                tried.append({"item": item, "ok": True})
                return {"ok": True, "tool": "use_item", "args": args, "item": item, "reply": _short(reply),
                        "tried": tried}
            if transport:  # the server may have used it: no next item on a new session
                tried.append({"item": item, "ok": False, "why": "transport", "error": _short(reply, 120)})
                return {"ok": False, "tool": "use_item", "args": args, "why": "transport",
                        "error": f"transport: {_short(reply, 120)}", "tried": tried}
            why, _detail = classify(reply)
            if why in ("gcd", "busy"):
                # the global cooldown, or casting something (A1: its bar, another hand's cast): every other item fails the
                # same way now; free again next round (GCD_WAIT_S), no long lock (review item 1: busy locked it 5 min)
                self.unavailable[f"item:{item}"] = now + GCD_WAIT_S
                left = _ms(_LEFT_MS, reply) if why == "busy" else None
                tried.append({"item": item, "ok": False, "why": why, **({} if left is None else {"left_ms": left}),
                              "error": _short(reply, 120)})
                break
            if why == "server_busy":  # A4: the server did not run it: nothing marked, the next item is tried
                tried.append({"item": item, "ok": False, "why": "server_busy", "error": _short(reply, 120)})
                continue
            if why == "school":  # A3 as for a spell: off the time the server says, the next item is tried
                left = _ms(_SCHOOL_LEFT, reply)
                wait = OTHER_WAIT_S if left is None else min(left / 1000.0, SCHOOL_LOCK_MAX_S)
                self.unavailable[f"item:{item}"] = now + wait
                tried.append({"item": item, "ok": False, "why": "school", "lock_s": round(wait, 1),
                              "error": _short(reply, 120)})
                continue
            if why == "cooldown":  # the potions' shared cooldown: every other one fails the same way now
                self.unavailable[f"item:{item}"] = now + ITEM_COOLDOWN_S
                tried.append({"item": item, "ok": False, "why": "cooldown", "error": _short(reply, 120)})
                break
            if _ITEM_ABSENT.search(str(reply)):  # none in the bags: a long back-off, the next item is tried
                n = self.item_absent[item] = self.item_absent.get(item, 0) + 1
                wait = min(ITEM_ABSENT_MAX_S, ITEM_ABSENT_S * 2 ** (n - 1))
                self.unavailable[f"item:{item}"] = now + wait
                tried.append({"item": item, "ok": False, "why": "absent", "retry_in_s": wait, "error": _short(reply, 120)})
                continue
            self.unavailable[f"item:{item}"] = now + ITEM_MISSING_S
            tried.append({"item": item, "ok": False, "why": "other", "error": _short(reply, 120)})
        return {"ok": False, "tool": "use_item", "error": "no item was used", "tried": tried}

    # ---- the water hand-off (TRADE in the module docstring) ---------------------------------------------------------
    def _member(self, v, what):
        pid = trade_mod.gid(v)
        if not self.party_ids:
            raise ValueError("no party ids: trade actions are refused")
        if pid not in self.party_ids:
            raise ValueError(f"{what} {v!r} is not a party member")
        return pid

    @staticmethod
    def _want(lst, what):
        """give / get of trade_accept_if: [] or [{"item": id, "name"?, "count": 1..MAX_COUNT}]."""
        if lst is None:
            return []
        if not isinstance(lst, list) or len(lst) > 1:
            raise ValueError(f"{what} must be [] or one item")
        out = []
        for w in lst:
            item, n = (w or {}).get("item"), (w or {}).get("count")
            if not isinstance(item, int) or isinstance(item, bool) or item < 1:
                raise ValueError(f"{what} item {item!r}")
            if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= trade_mod.MAX_COUNT:
                raise ValueError(f"{what} count {n!r}")
            name = w.get("name")
            out.append({"item": item, "count": n, **({"name": name} if isinstance(name, str) else {})})
        return out

    def _trade_call(self, calls, tool, args=None):
        """One game call of a trade action, kept in its result's "calls". -> (ok, reply, transport)"""
        ok, reply, transport = self._call(tool, args)
        text = reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False, default=str)
        calls.append({"tool": tool, **({"args": args} if args else {}), "ok": ok,
                      ("reply" if ok else "error"): _short(text, 400)})
        return ok, reply, transport

    def _trade_view(self, calls, res):
        """trade_status -> its view (decide/trade.py), or None with res filled in (why "transport" / "status")."""
        ok, reply, transport = self._trade_call(calls, "trade_status")
        if transport:
            res.update(ok=False, why="transport", error=f"transport: {_short(reply, 120)}")
            return None
        v = trade_mod.view(reply) if ok else None
        if v is None:
            res.update(ok=False, why="status", error=f"trade_status unreadable: {_short(reply, 120)}")
            return None
        res["status"] = trade_mod.summary(v)
        return v

    def _trade_done(self, res, ok, reply, transport, what):
        """Fill in the result of the action's last call."""
        if ok:
            res.update(ok=True, reply=_short(reply))
        elif transport:
            res.update(ok=False, why="transport", error=f"transport: {_short(reply, 120)}")
        else:
            res.update(ok=False, why=what, error=_short(reply))
        return res

    def _trade_open(self, action):
        target = self._member(action.get("target"), "target")
        res = {"ok": False, "tool": "trade_open", "args": {"target": target}, "calls": []}
        if self.dry_run:
            return {**res, "ok": None, "dry_run": True}
        v = self._trade_view(res["calls"], res)
        if v is None:
            return res
        if v["trading"]:
            if v["partner"]["id"] == target and action.get("join") is True:
                return {**res, "ok": True, "open": "already"}   # the server opened it for both: nothing more to send
            if v["partner"]["id"] == target:   # the giver starts, yet a window is open: another hand's, not ours
                return {**res, "why": "busy", "error": "a trade with him is open already (not opened by this guard)"}
            return {**res, "why": "busy", "error": f"in a trade with {v['partner']['name'] or v['partner']['id']}"}
        res["open"] = "interact"
        return self._trade_done(res, *self._trade_call(res["calls"], "interact", {"target": target}), "interact")

    def _trade_offer(self, action):
        partner = self._member(action.get("partner"), "partner")
        item, n = action.get("item"), action.get("count")
        if not isinstance(item, int) or isinstance(item, bool) or item < 1:
            raise ValueError(f"item {item!r}")
        if n is not None and (not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= trade_mod.MAX_COUNT):
            raise ValueError(f"count {n!r}")
        args = {"item": item, **({"count": n} if n is not None else {})}
        res = {"ok": False, "tool": "trade_offer", "args": args, "calls": []}
        if self.dry_run:
            return {**res, "ok": None, "dry_run": True}
        v = self._trade_view(res["calls"], res)
        if v is None:
            return res
        if not v["trading"]:
            return {**res, "why": "not_open", "error": "the trade window is not open"}
        if v["partner"]["id"] != partner:
            return {**res, "why": "busy", "error": f"in a trade with {v['partner']['name'] or v['partner']['id']}"}
        if v["theirs"]["items"] or v["theirs"]["gold"]:
            return {**res, "why": "their_side", "error": "the partner offers something: not ours to fill in"}
        mine = v["mine"]["items"]
        if mine:
            same = all(i["id"] == str(item) for i in mine) and (n is None or sum(i["count"] for i in mine) == n)
            if same:
                return {**res, "ok": True, "offered": "already"}
            return {**res, "why": "my_side", "error": "something else of ours is in the window already"}
        return self._trade_done(res, *self._trade_call(res["calls"], "trade_offer_item", args), "offer")

    def _trade_accept_if(self, action):
        e = action.get("expect")
        if not isinstance(e, dict):
            raise ValueError("needs expect")
        expect = {"partner": self._member(e.get("partner"), "partner"), "give": self._want(e.get("give"), "give"),
                  "get": self._want(e.get("get"), "get")}
        if isinstance(e.get("partner_name"), str):
            expect["partner_name"] = e["partner_name"]
        res = {"ok": False, "tool": "trade_accept_if", "args": {"expect": expect}, "calls": []}
        if self.dry_run:
            return {**res, "ok": None, "dry_run": True}
        v = self._trade_view(res["calls"], res)
        if v is None:
            return res
        verdict, reasons = trade_mod.check(v, expect)
        res["check"] = verdict
        if reasons:
            res["reasons"] = reasons
        if verdict == "unreadable":
            return {**res, "why": "status", "error": "; ".join(reasons)}
        if verdict == "closed":
            return {**res, "why": "closed", "error": "not in a trade"}
        if verdict == "other":
            return {**res, "why": "busy", "error": "; ".join(reasons)}
        if verdict == "mismatch":   # ours, but not what was agreed: never accepted, closed instead
            ok, reply, transport = self._trade_call(res["calls"], "trade_cancel")
            res.update(why="declined", cancelled=bool(ok), error="declined: " + "; ".join(reasons))
            if transport:
                res["why"] = "transport"
            return res
        if v["mine"]["accepted"] is True:
            return {**res, "ok": True, "accepted": "already"}
        res["accepted"] = "now"
        return self._trade_done(res, *self._trade_call(res["calls"], "trade_accept"), "accept")

    def _trade_cancel(self, action):
        partner = self._member(action.get("partner"), "partner")
        res = {"ok": False, "tool": "trade_cancel", "args": {"partner": partner}, "calls": []}
        if self.dry_run:
            return {**res, "ok": None, "dry_run": True}
        v = self._trade_view(res["calls"], res)
        if v is None:
            return res
        if not v["trading"]:
            return {**res, "ok": True, "cancelled": "not_trading"}
        if v["partner"]["id"] != partner:
            return {**res, "why": "busy", "error": f"in a trade with {v['partner']['name'] or v['partner']['id']}"}
        res["cancelled"] = "now"
        return self._trade_done(res, *self._trade_call(res["calls"], "trade_cancel"), "cancel")

    # ---- did an accepted cast fail after all (decide/castwatch.py) ---------------------------------------------------
    def read_events(self, timeout=EVENTS_TIMEOUT_S):
        """One `events` call (the messages the character received since the last call: this guard is its only
        reader), short timeout. -> (True, [line, ...]) or (False, error text); None in a dry run (nothing is sent).
        A failed call is only reported: nothing is marked. A timeout keeps the session (review-events-d item 2: the
        answer only came late, the session is fine; dropping it cost the round's cast a new session, 3 more requests,
        each time the backend was slow); any other transport error drops it as for every call."""
        if self.dry_run:
            return None
        ok, reply, transport = self._call("events", {}, timeout=timeout, keep_on_timeout=True)
        if not ok:
            return False, ("transport: " if transport else "") + _short(reply, 120)
        lines = reply.get("events") if isinstance(reply, dict) else None
        if not isinstance(lines, list):
            return False, f"unreadable reply: {_short(reply, 120)}"
        return True, [x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, default=str) for x in lines]

    def cancel_cast(self, accept, now=None, keep_gcd=False):
        """The server reported that an accepted cast failed (decide/castwatch.py): take back what its acceptance set
        (accept: last_accept as it was then), where nothing newer replaced it: the backstop cast_ok_t, the own-cooldown
        mark and the time it was cast at (the global cooldown and the cooldown did not start). keep_gcd (an
        interrupted cast bar, review-events-d item 4: the bar began, the global cooldown ran from its start): the
        backstop stays, only the cooldown mark and the cast time go (a cast bar's own cooldown starts at its end).
        -> names of what was still running: "gcd_backstop" (cast_ok_t within GCD_S), "own_cooldown"."""
        if not isinstance(accept, dict) or not accept.get("spell"):
            return []
        now = self.clock() if now is None else now
        name, out = accept["spell"], []
        if not keep_gcd and self.cast_ok_t is not None and self.cast_ok_t == accept.get("ok_t"):
            if now - self.cast_ok_t < GCD_S:
                out.append("gcd_backstop")
            self.cast_ok_t = accept.get("ok_before")
        cd = accept.get("cd_until")
        if cd is not None and self.unavailable.get(name) == cd:
            if cd > now:
                out.append("own_cooldown")
            if accept.get("cd_before") is None:
                self.unavailable.pop(name, None)
            else:
                self.unavailable[name] = accept["cd_before"]
        if self.cast_at.get(name) == accept.get("at"):
            if accept.get("at_before") is None:
                self.cast_at.pop(name, None)
            else:
                self.cast_at[name] = accept["at_before"]
        return out

    # ---- the one read-only query a tree may ask (decide/trees/realspots.py path_check) ---------------------------
    def path_plan(self, here, to, now=None):
        """The server's navmesh route from where the character stands to `to` (path_plan: read-only, it moves
        nothing), for realspots' fallback behind the switch spot_path_check. An answer for that point (rounded to
        1 yd) asked within PATH_CACHE_S from within PATH_FROM_YD of here is given again without a call; else one call
        with PATH_TIMEOUT_S per socket operation (not per call: how long the round can wait is at PATH_TIMEOUT_S), at
        most one per PATH_EVERY_S (the round waits for it). A failed call (refused, transport,
        an answer that is no route) is not kept; the next try waits PATH_EVERY_S all the same.
        -> {"reachable", "status", "total_yd", "cached"} or {"error", "cached": False}; None when nothing is asked
        (a dry run sends nothing; the rate limit) and nothing kept fits."""
        now = self.clock() if now is None else now
        x, y, z = _xyz(list(to)[:3], "to")
        h = _xyz(list(here)[:3], "here")
        key = (round(x), round(y), round(z))
        hit = self.path_cache.get(key)
        if hit and now - hit["t"] <= PATH_CACHE_S and \
                ((hit["from"][0] - h[0]) ** 2 + (hit["from"][1] - h[1]) ** 2 + (hit["from"][2] - h[2]) ** 2) \
                <= PATH_FROM_YD ** 2:
            return {**hit["answer"], "cached": True}
        if self.dry_run or (self.path_t is not None and now - self.path_t < PATH_EVERY_S):
            return None
        self.path_t = now
        ok, reply, transport = self._call("path_plan", {"x": x, "y": y, "z": z}, timeout=PATH_TIMEOUT_S,
                                          keep_on_timeout=True)
        if not ok:
            return {"error": ("transport: " if transport else "") + _short(reply, 120), "cached": False}
        if not isinstance(reply, dict) or not isinstance(reply.get("status"), str):
            return {"error": f"unreadable reply: {_short(reply, 120)}", "cached": False}
        ans = {"reachable": reply.get("reachable"), "status": reply.get("status"), "total_yd": reply.get("total_yd")}
        for k in [k for k, v in self.path_cache.items() if now - v["t"] > PATH_CACHE_S]:
            del self.path_cache[k]
        if len(self.path_cache) >= PATH_CACHE_MAX:
            del self.path_cache[min(self.path_cache, key=lambda k: self.path_cache[k]["t"])]
        self.path_cache[key] = {"t": now, "from": h, "answer": ans}
        return {**ans, "cached": False}

    def stop_follow_now(self, timeout=STOP_FOLLOW_TIMEOUT_S):
        """When the guard exits: end the server-side follow (the server keeps it going after the guard is gone).
        One call with a short timeout. -> the result, or None in a dry run (nothing is sent)."""
        if self.dry_run:
            return None
        t0 = time.perf_counter()
        ok, reply, transport = self._call("stop_follow", {}, timeout=timeout)
        res = {"ok": ok, "tool": "stop_follow", ("reply" if ok else "error"): _short(reply),
               "ms": round((time.perf_counter() - t0) * 1000)}
        if transport:
            res["why"] = "transport"
        return res

    def close(self):
        if self.client is not None and hasattr(self.client, "close"):
            self.client.close()
        self.client = None
