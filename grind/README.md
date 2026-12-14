# 自动刷怪（grind）

wow 指挥官 2026-12-12（msg_7b69551d12a9、msg_5fd0df4502a0、msg_07d023610749，用户确认）。主力一次只拉一只合适的怪，打架由守护负责，拾取交给 loot+。grind 自己只发一种动作：主力的 `attack`，开怪没成功时补一个 `stop_attack`。另外还会做这几件事：每 10 分钟读一次五人的 `status`（算经验），开了 `--quest-targets` 时读任务日志（`quest_log`），开了 `--centers` 时调用长途移动去下一个中心点。
- **任务目标只算当前区域的**（wow 指挥官 msg_1b34a830e981；2026-12-13 20:12 STV，Badlands 的 buzzard、lesser rock elemental 还在任务目标里，每条「没有合适的怪」都列出它们）：grind 记住每种怪在哪些区域见过（`data/grind/mob_zones.json`：每轮采集记录里看到的怪记在主力当时的区域；文件不存在时先从 `logs/grind.jsonl` 的拉怪 / 战斗点，和 loot+ 的尸体行配上长途移动那时主力的位置，按 `data/coords-1.12.1` 的区域矩形算出区域）。读任务日志时，一个任务目标只在别的区域见过、没在主力现在的区域见过，就不算进去（`core.zone_filter`），`quest_targets` 行带 `other_zones`（这些目标和它们的区域）和 `zone`；从没见过的照常算。
- **空等 60 秒后可以拉 2 只一组**（wow 指挥官 msg_79054a65455f；2026-12-13 20:12–20:14 STV Kurzen 营地空等 120 秒，`alone_yd` 20 和半径都不改）：连续 `PAIR_AFTER_S`（60）秒没有可拉的单只后，一只本来因为「旁边还有怪」被排除的怪，如果它 20 码内只有一只同伴、同伴离它不超过 `PAIR_YD`（10）码、同伴 20 码内没有第三只敌对、两只都是普通怪（不是精英 / 稀有 / 首领）、等级都不高于主力、同伴还没在打人，就可以拉（同伴不是目标也行，顺带打掉；单只永远优先）。每拉一组记一行 `pull_pair`（两只的名字、等级、离主力几码）、`apart_yd`、`waited_s`。今天那堆 3 只 Medicine Man（互相 3.3–9.3 码）仍然不拉。测试 `test_grind.Pairs`。
- **`--level-below N`**（wow 指挥官 msg_762a6ef1b546；2026-12-13 21:05 STV 河边，L30 的 River Crocolisk 比 L36 主力低 6 级，默认的 5 级把它排除了）：最多比主力低 N 级的怪才拉（默认 5，和以前一样；0–8）。灰名怪永远不拉，灰名线按服务器的算法（`core.grey_level`，MaNGOS 的 XP::GetGrayLevel：5 级以下 0；39 级以下是 等级 − 5 − 等级÷10；59 级以下是 等级 − 1 − 等级÷5；60 级是 51），36 级是 28，所以 L36 用 `--level-below 8` 也只到 L29。look 返回的 `difficulty` 不用（服务器对 L36 把 L30–32 的怪也标成 trivial）。

- **不拉水下的怪**（wow 指挥官 msg_0b6b1de2af6c；2026-12-13 23:15–23:30 STV，grind 在河里拉 Snapjaw Crocolisk（23:29 那只 z −0.9），五人反复潜水憋气，最少只剩 15.5 秒）：
  - 水下的点来自三处：
    1. 长途移动水下记忆（`data/longmove/water.json`）里主力当前地图上的潜水点；
    2. 五个守护日志里最近 2 小时的水下呼吸行（notice / important / warning / stuck / unstuck / unfollow 的 `at`，surface 行的 `from`；每个文件只读最后 2 MB，每 60 秒重读）。日志里没有地图，只取离这次运行的中心 300 码内的点，按时间留最新的；
    3. grind 自己每轮记下的：有人 breath 条在掉（`state` 是 draining、在游泳）时的位置。打架、拉怪、走路时也记；按人去重（离他上一个点 3 码内不记）；按地图存在 `data/grind/wet.json`，下次运行也用，每张图最多 2000 个点。breath 条在回涨（上岸后）不算。
  - 一只怪离任何一个水下点水平 ≤ `WET_NEAR_YD`（25）码、而且 z ≤ 那个点的 z + `WET_DZ`（1）码，就当在水面以下，不拉；成对拉的时候它的同伴也要满足这一条。"没有合适的怪"里列成「在水下 N 只」。岸上比水下点高 1 码以上的照拉（2026-12-13 那里的人在 z 8.0 左右开始憋气，岸边是 z 10.2）。
  - 点或坐标里有坏数字时当作没有水，不会让 grind 出错。
  - `--water-ok` 关掉这条。测试 `test_grind.UnderWater`。

    python3 -m grind [--center x,y | --centers "0:x,y,z;0:x,y,z"] [--radius 80] [--minutes 10]
                     [--targets "A,B"] [--quest-targets] [--only-targets] [--empty-s 60]
                     [--notify term_...] [--notify-role commander] [--water-ok] [--pack-max 2|3]
                     [--parent-pid <控制台 pid>]

停下时（任何原因），如果长途移动正在走的是 grind 自己发起的那一趟（按发起时的 `to` 对比；wow 指挥官 msg_99ecea5d7eac：2026-12-14 02:46 grind 停了，它发起的移动还在走，把已经炉石回城的人往回拉），就发一次 `POST /api/longmove/stop`（一行 `stop_move`）；别人发起的移动、或者已经不在 moving 的，不碰。

停止：写 `logs/grind.stop`，或者 `--minutes` 到时、父进程退出、有人死亡、连续 3 场异常战斗时自己停下。停下时用 `--notify` 发一条 orca 消息；`--notify-role <角色>`（可以给多个）经采集发给注册了这个角色、收 grind 事件的会话（`collector/README.md`「Orca 会话注册、静止检测和包裹快满」）。日志在 `logs/grind.jsonl`。

## 每秒一轮（`runner.py`；规则是纯函数，在 `core.py`）

- **开怪的条件**：全队活着、都读得到；没人在战斗；离上一场打完已过 `calm_s`（4）秒；loot+ 已经为上一场写出新一轮的汇总（最多等 `loot_wait_s` 20 秒）；长途移动不在走；loot+ 不是 running / waiting 状态，也没加锁（让位 yielded 不算忙）；还没有活着的羊（`data/marks` 里守护的变羊标记，坦克已经开打的 woken 不算；用户规则"还有被变羊后的怪没有击杀的时候，不能向下一个目标移动"，指挥官 2026-12-13 msg_0efb8c86afe9：没有别的怪在打队伍时坦克会去打羊，grind 只等它打掉，不拉下一只；标记读不了就照旧不管）；所有人血量 ≥ `hp_min`（70%）；治疗、法师蓝 ≥ `mana_min`（60%）。
- **挑怪**（`core.pick`）：离中心 `radius_yd`（80）码内；敌对的普通 creature，不挑精英、稀有、首领、NPC；等级在主力 −`level_below`（5）到 +`level_above`（2）之间；没目标、满血（没被别人动过）；`alone_yd`（20）码内没有别的敌对怪；主力到它的直线 `line_yd`（15）码内没有别的敌对怪；不在禁行区（`data/longmove/zones.json`）里，主力到它的直线也不穿过禁行区。`--targets` 里的名字和 `--quest-targets` 算出的任务怪排最前，然后按离主力从近到远；加 `--only-targets` 时只挑这些名字。
- **开怪**：先写 `data/grind/pull.json`（`{member, t, until}`）。loot+ 看到这个标记，就知道主力往怪那边走是 grind 的移动，不会当成别人在移动他而让位。然后发 `attack`，坦克自己跑过去。`pull_s`（15）秒内没进入战斗，就发 `stop_attack`，这只怪 `skip_s`（300）秒内不再挑。
- **成对和成团**（指挥官 msg_79054a65455f、msg_427f1ebd123b）：连续 `PAIR_AFTER_S`（60）秒挑不到单只时，可以拉一对：一个伙伴，10 码内，两只都不高于主力等级，任何一只 20 码内没有第三只。加 `--pack-max 3` 时还可以拉三只一团：2 个伙伴，都在目标 20 码内，而且每个离目标或另一个伙伴 12 码内；都是普通怪，不高于主力等级 +1（`--level-above` 更小时按它）；20 码内没有第四只；精英 60 码规则对每只都算。默认 `--pack-max 2`，只拉单只或一对。
- **战斗中**：记录异常（`core.fight_trouble`）：在打队伍的怪比拉的时候多（拉单只 2 只以上，拉一对 3 只以上，拉一团 4 只以上）、精英 / 稀有 / NPC 在打队伍、有人血量低于 `low_hp`（30%）。有人死亡立刻停。打完一场有异常就计数，连续 `abnormal_max`（3）场异常就停。不是 grind 拉的怪打过来时，交给守护打，打完再继续。
- **经验**：开始时、之后每 `xp_every_s`（600）秒、停下时，各记一行五人的经验增量和每小时经验（`status` 的 `xp.cur` / `xp.next` 和 `level_num`；升级也能算对）。

## 启动时先走到中心（指挥官 msg_acadce7ef10c）

11:25 在 Swamp of Sorrows，中心 (-10450,-2860)、半径 80 码，五人却站在 145 码外，grind 只在中心附近找怪，空转了 2 分钟。现在第一次可以开怪时，主力离中心（`--center` 或 `--centers` 的第一个）超过 `radius_yd`，就先调用长途移动 `POST /api/longmove/start` 把队伍带过去，记一行 `move_to_center`（`start`：`to`、`from_yd`、`radius_yd`；`arrived`；`not_arrived`；`refused`）。grind 发给长途移动的换中心 / 回中心都带 `near_fight_yd: 40`（`NEAR_FIGHT_YD`，wow 指挥官 msg_c80c16075d5c 第 1 条）：离中心 40 码内打起来照旧停下交回；更远的只有中心 60 码内有 3 只以上敌对或有精英 / 稀有（怪堆）才停，否则打完接着走（见 longmove/README.md 的 `near_fight_yd`）。`--center x,y` 没有 z，就用主力现在的 z。以下情况直接停下并写明原因，不空转：

- 中心离长途移动的水下记忆（`data/longmove/water.json`）不到 15 码："中心在水里"；
- 长途移动拒绝出发，或者没走到（停下、没到中心 30 码内）；
- 走到时主力在游泳。

换中心（`--centers` 轮换）和以前一样。

**找不到怪时写清原因**：挑不到怪时，等待原因写成"没有合适的怪：半径 80 码内没有 Sorrow Crocolisk（视野里最近的在中心 200 码外）；视野里的怪：在半径外 5 只、等级不合适 2 只……"。`--targets` 和任务怪里每个在半径内找不到的名字都会列出来（视野里也没有时写"视野里也没有"），后面是视野里每条规则各排除了几只。这一行在缺的目标变了时就写，否则最多 30 秒写一次，带 `no_target_s`（已经多久没找到怪）。

## 任务怪（`--quest-targets`，`core.quest_targets`）

每 `quest_s`（120）秒读一次五人的任务日志，算出还需要哪些怪：① 击杀目标（`type: kill`，have < need，任务还没完成）的怪名；② 收集目标（`type: collect`）的物品，在 loot+ 学到的掉落表（`data/lootplus/drops.json`）里查哪种怪掉过它，怪名从 loot+ 日志的尸体记录里按 entry 取。名单有变化时记一行 `quest_targets`。掉落表只认 loot+ 拾到过的怪，所以从没拾过的任务怪要用 `--targets` 手动写上名字。

## 轮换中心点（`--centers`）

从第一个中心点开始刷。到了一个中心点（长途移动到达，或停在它 30 码内）后，主力的 z 和中心点的 z 差超过 `center_dz_yd`（30）码时记一行警告（`center: "z_far"`、`dz`、`warning`："可能走到了上面的一层"），只记录、不改行为（指挥官 2026-12-13 msg_2980f8a1cbf3；走错高度时长途移动自己的方向校验会停下）。中心点 z 写 0 表示没给 z，不查。全队可以开怪、却 `empty_s`（60）秒都挑不到怪时，调用长途移动 `POST /api/longmove/start` 去下一个中心点（到最后一个后再从第一个开始），等它到达（或停下）再接着刷。长途移动拒绝出发（比如守护不在实战）或者没走到，连续次数达到 `max(2, 中心点个数)` 时 grind 停下。

## 测试

    python3 -m unittest discover -s grind/tests -t .
