"""How long the collector has not seen the party (wow commander 2026-12-14 msg_0e06f5859ea9 / msg_95363b472332):
2026-12-14 02:42-02:49 the game server's server_busy left the collector blind to all five for 35-40 s of every minute
while the guards' "stale" stayed 0 (the record itself was fresh every round, only its members were ok: false), so
nobody knew the guards could see no one.

Each round: every member's last_ok_s (seconds since its last good read; 0 when read now; None when never read) and
the record's blind_s (the least of them: how long the whole party has been unseen; 0 when anyone was read). A blind
spell begins when blind_s reaches START_S, ends at the first round anyone is read: one "begin" and one "end" a spell
(with how long, and the causes: busy / 502 / not_in_world / timeout / other), one Orca "blind" event once a spell
reaches ORCA_S. The guards' decisions are unchanged (an unread member is not acted on, as before)."""

START_S = 3.0     # a spell of this long is a key event (the console's 守护看不到人)
ORCA_S = 10.0     # ... and at this long the sessions that take "blind" are told (once a spell)


def cause_of(error):
    s = str(error or "")
    if "server_busy" in s or "server busy" in s:
        return "busy"
    if "not in world" in s:
        return "not_in_world"
    if "502" in s or "Bad Gateway" in s:
        return "502"
    if "timed out" in s.lower() or "timeout" in s.lower() or "deadline" in s.lower():
        return "timeout"
    return "other"


class BlindWatch:
    """feed(members, now) once a round -> (fields for the record, events [dict] to log / tell)."""

    def __init__(self, names):
        self.names = list(names)
        self.last_ok = {}          # name -> when it was last read
        self.spell = None          # {"since", "causes": {cause: member-rounds}, "told": bool} while blind

    def feed(self, members, now):
        members = members or {}
        causes = {}
        for n in self.names:
            m = members.get(n) or {}
            if m.get("ok"):
                self.last_ok[n] = now
            else:
                c = cause_of(m.get("error"))
                causes[c] = causes.get(c, 0) + 1
        last = {n: (round(now - self.last_ok[n], 1) if n in self.last_ok else None) for n in self.names}
        anyone = any(v == 0 for v in last.values())
        known = [v for v in last.values() if v is not None]
        # review-detach-blind 1: nobody read since this collector started (restarted in an outage): the spell's age
        blind = 0.0 if anyone else (min(known) if known else
                                    round(now - self.spell["since"], 1) if self.spell is not None else 0.0)
        events = []
        if anyone:
            if self.spell is not None and self.spell.get("begun"):
                events.append({"blind": "end", "after_s": round(now - self.spell["since"], 1),
                               "causes": dict(self.spell["causes"]), "told": self.spell["told"]})
            self.spell = None
        else:
            if self.spell is None:
                # the spell began at the round after the last good read (or now, when nobody was ever read)
                since = max(self.last_ok.values()) if self.last_ok else now
                self.spell = {"since": since, "causes": {}, "told": False, "begun": False}
            for c, k in causes.items():
                self.spell["causes"][c] = self.spell["causes"].get(c, 0) + k
            long_s = now - self.spell["since"]
            if not self.spell["begun"] and long_s >= START_S:
                self.spell["begun"] = True
                events.append({"blind": "begin", "after_s": round(long_s, 1), "causes": dict(self.spell["causes"])})
            if self.spell["begun"] and not self.spell["told"] and long_s >= ORCA_S:
                self.spell["told"] = True
                events.append({"blind": "tell", "after_s": round(long_s, 1), "causes": dict(self.spell["causes"])})
        if not anyone and not known and self.spell is not None:
            blind = round(now - self.spell["since"], 1)
        return {"blind_s": blind, "last_ok_s": last}, events

    @staticmethod
    def text(ev):
        """The Orca message of a "tell" event (Chinese)."""
        zh = {"busy": "服务器忙", "not_in_world": "不在游戏世界里（掉线）", "502": "游戏接口 502", "timeout": "超时",
              "other": "其他错误"}
        cs = "、".join(f"{zh.get(c, c)} {k} 人次" for c, k in sorted((ev.get("causes") or {}).items(),
                                                                   key=lambda x: -x[1]))
        return (f"【守护看不到人】采集已经连续 {ev.get('after_s')} 秒一个人都读不到（{cs or '原因不明'}）。"
                "守护在读不到时不会行动。请领航员先停 grind、不要开新怪，等恢复后再继续。")
