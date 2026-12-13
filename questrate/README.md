# questrate：每个角色每小时交了几个任务（只读）

用户铁律（指挥官 2026-12-13 msg_b21dfa4eeced）："1 小时内每个角色至少交付 3 个任务"。这个工具只统计，不操作角色，自己不发任何游戏调用。

## 用法

在仓库根目录：

```
python3 -m questrate                 # 最近 60 分钟，每人至少 3 个
python3 -m questrate --window 30     # 最近 30 分钟
python3 -m questrate --need 2        # 换一个达标线
python3 -m questrate --json          # JSON，给指挥官巡检读
```

文字输出每人一行：最近 N 分钟交了几个、还差几个（或"达标"）、上次交是几分钟前（任务号和标题）、窗口里每个任务的时间；最后一行是全队合计和几人达标。某人的任务日志读数超过 5 分钟没更新时，那一行会注明（这段时间交的任务可能还没记上）。

JSON 的结构：`{"now", "window_min", "need", "members": {名字: {"count", "missing", "ok", "last_min", "last": {time, quest, title}, "quests": [...], "read_age_s", "stale"}}, "party": {"count", "ok_members", "missing"}}`。

## 数据从哪来

- collector 本来就每 60 秒读一次每人的任务日志（`quest_log`，`collector/config.json` 的 `quests_s`），结果写在 `data/party_items.json`。现在每次读到后，collector 会和这个人上一次的读数比较（`questrate/core.py` 的 `Tracker`，在 `collector/runner.py` 的 `note_quests` 里调用）：
  - 上次状态是 `complete`、这次不见了 → 交了任务，记一行 `{"event": "turnin", "t", "time", "member", "quest", "title", "gap_s", ...}`；
  - 上次不是 `complete`（incomplete、failed）、这次不见了 → 记 `gone`（放弃或失败），不算交付。
- 记录写在 `data/questrate/turnins.jsonl`；每人最后一次读数存在 `data/questrate/state.json`，collector 重启后和重启前的那次读数比（`gap_s` 是两次读数隔了多久）。collector 日志里也有一行 `questrate`。
- `xp_gain`（两次读数之间涨了多少经验，包括杀怪的经验）只有 status 回复里带经验时才有值；collector 的 status 只读部分字段，所以现在是 null，不影响计数。

## 已知限制

- 接任务和交任务都发生在两次读数之间（不到 60 秒）时看不到。
- 只从这次 collector 重启以后开始记，之前交的任务没有记录。
- 状态是 `complete` 的任务被放弃，会被误记成交付（很少见）。

## 测试

`python3 -m unittest discover -s questrate/tests -t .`；collector 一侧在 `collector/tests/test_party_items.py` 的 `QuestRate`。
