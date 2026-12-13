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
- **死亡**：一个人连续两次读到死了（dead / ghost，单次读数可能跳动）报一次，活过来后再死才再报。
- **长途移动停滞**：长途移动是 stopped 状态，而且 `longmove_stopped_min`（5）分钟没有新事件。每次停下报一次，报警里写明它停下的原因。
- 同一个人报过一次，要等他动了（或出现了正当原因）才会再报；同时静止的人合成一条报警（五个人都静止就是"全队静止"）。

## 报警

- 每条报警写进 `logs/stillwatch.jsonl`（`alarm`、`members`、`body`）。
- 发给 `notify_to`（指挥官）一条 Orca status，两条消息之间至少隔 `min_gap_s`（300）秒，中间的报警合进下一条。内容包括：谁、在哪（地图、区域、坐标）、静止多久、长途移动的状态和原因、每个人守护最近的动作，以及之前的正当原因。

## 测试

`python3 -m unittest discover -s stillwatch/tests -t .`
