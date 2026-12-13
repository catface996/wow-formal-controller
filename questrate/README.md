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
- **接了马上交**（指挥官 msg_6037960de8e2：Q657 在 Quae 接、几秒后在 Kinelory 交，夹在两次读取之间没记到）另有两个信号，写同样的 `turnin` 行，带 `source`：
  - `rewarded`：操作会话跑 `collector.quests` 时，服务器的 quest_detail 说某人的某个任务已领奖，而缓存（`data/wowhead/party.json`）里上次（`since`）还不是已领奖 → 这段时间里交了。第一次见到就是已领奖的不算（可能是很早以前交的）。只有 `collector.quests` 跑到这个任务、缓存过期（30 分钟）时才会发现，所以时间可能晚。
  - `receipt`（回执）：操作会话 `complete_quest` 成功后马上跑一次，时间最准：
    ```
    python3 -m questrate.receipt Owenlight Owenblade --quest 657
    python3 -m questrate.receipt Owenlight --quest 657 --time 2026-12-13T09:33:00Z --source backfill --note "补记"
    ```
    标题不写会按任务号依次找：之前的记录、每人最后一次任务日志读数（`data/questrate/state.json`、`data/party_items.json`）、`collector.quests` 的缓存（`data/wowhead/zone-*.json`）；都找不到就显示成 `Q225（标题未知）`，不会显示 None（指挥官 msg_ef4a4c1693a3）。已经写进去、没有标题的旧记录，统计时也按同样的办法补上。不调用游戏。
- 三个信号只追加，读的时候合并（`questrate/core.py` 的 `merge`），同一次交付只算一次：同一人同一任务相隔 15 分钟（`DUP_S`）以内的算一次；`rewarded` 行和它 `since` 之后的任何一行算一次；只有 `rewarded` 一行时，用中间那条 `gone` 的时间，没有就用发现的时间（标 `approx`）。
- 记录写在 `data/questrate/turnins.jsonl`；每人最后一次读数存在 `data/questrate/state.json`，collector 重启后和重启前的那次读数比（`gap_s` 是两次读数隔了多久）。collector 日志里也有一行 `questrate`。
- `xp_gain`（两次读数之间涨了多少经验，包括杀怪的经验）只有 status 回复里带经验时才有值；collector 的 status 只读部分字段，所以现在是 null，不影响计数。

## 已知限制

- 接任务和交任务都发生在两次读数之间（不到 60 秒）时，任务日志看不到；靠回执或已领奖信号补上（见上）。
- 只从这次 collector 重启以后开始记，之前交的任务没有记录。
- 状态是 `complete` 的任务被放弃，会被误记成交付（很少见）。

## 测试

`python3 -m unittest discover -s questrate/tests -t .`；collector 一侧在 `collector/tests/test_party_items.py` 的 `QuestRate`。
