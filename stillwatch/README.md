# stillwatch：静止检测（只读）

指挥官 2026-12-13 msg_fd89cb7e1b81（用户需求）。持续盯着五个人：没有正当原因却一直不动，或者长途移动停下后一直没有新动作，就报警。只读：读采集的快照、长途移动和 loot+ 的状态、任务日志读数、守护的决策记录；不调用任何游戏工具，不移动任何人，不针对任何地点写特例。

## 运行

```
python3 -m stillwatch --parent-pid <控制台 pid>   # 每 5 秒检查一次，Ctrl-C 或 logs/stillwatch.stop 停止
python3 -m stillwatch --once                      # 只检查一次，打印报警，不发消息
```

## 规则（参数在 `stillwatch/config.json`）

- **静止**：一个人 `still_min`（3）分钟内水平移动不到 `move_yd`（3）码，而且这段时间里没有正当原因。
- **正当原因**（这段时间里出现过就从那时起重新计时）：在战斗或被打、吃喝（Drink / Food / Refreshment）、在飞行、在交通工具上、长途移动正在进行（它自己有等船、等人、卡住这些超时）、loot+ 在拾取、任务日志有变化（交了或接了任务，一般是在和 NPC 对话）。
- **有意等待**（指挥官 msg_a61b06b33905）：重启服务期间（维护标记 `run/maintenance.json`），或者某人处于 `decide.manual` 人工接管（`data/manual/<名>.json`，守护暂停跟随）时，不算静止，也不重新计时；但超过预计时长的 2 倍仍然报警，而且静止时间从他停下时算起（所以会立即报），报警里写明哪个等待超时了。维护期间也不报长途移动停滞。没写预计时长按 10 分钟算，预计时长最多算 120 分钟，防止忘了删标记。
- **grind 在刷怪**（指挥官 msg_ec97549c1082：10:31 起领航员用 `python3 -m grind` 刷怪，本来就不用 longmove，却报了"longmove 停下 5 分钟"）：有 `python3 -m grind` 进程在跑，而且 `logs/grind.jsonl` 在 `grind_active_s`（180）秒内有新的一行（拉怪、战斗、等拾取、换中心……），就算所有人的正当原因，也不报长途移动停滞；长途移动的停滞时间从 grind 最后一次在干活时算起。进程在但 180 秒没有新的一行就不算原因（grind 卡住了），照样报警。日志最后一行是 stopped、或者进程没了，也不算。
- **全队读不到**（指挥官 msg_aa15907a3f19：11:33 游戏网关 502，之后五人都是 not in world）：没有一个人的读数是 ok 时，不报静止、也不报 longmove 停滞；持续 `unreadable_min`（2）分钟报一次"五人都读不到"，写明各人的错误（not in world 时提示要 enter_world：`python3 -m collector.reenter`）。恢复读数时发一条"恢复读数"，静止和 longmove 停滞都从恢复那一刻重新计时。
- **死亡**：一个人连续两次读到死了（dead / ghost，单次读数可能跳动）报一次，活过来后再死才再报。
- **长途移动停滞**：长途移动是 stopped 状态，而且 `longmove_stopped_min`（5）分钟没有新事件。每次停下报一次，报警里写明它停下的原因。
- 同一个人报过一次，要等他动了（或出现了正当原因）才会再报；同时静止的人合成一条报警（五个人都静止就是"全队静止"）。

## 维护标记

重启服务的人（蜥蜴脑）在重启前写、重启完删：

```
python3 -m stillwatch.maint on --minutes 5 --why "重启守护"
python3 -m stillwatch.maint off
python3 -m stillwatch.maint show
```

## 报警

- 每条报警写进 `logs/stillwatch.jsonl`（`alarm`、`members`、`body`）。
- 发给 `notify_to`（指挥官）一条 Orca status，标题以 `[stillwatch]` 开头（和蜥蜴脑本人的消息区分），两条消息之间至少隔 `min_gap_s`（300）秒，中间的报警合进下一条。内容包括：谁、在哪（地图、区域、坐标）、静止多久、长途移动的状态和原因、每个人守护最近的动作，以及之前的正当原因。

## 测试

`python3 -m unittest discover -s stillwatch/tests -t .`
