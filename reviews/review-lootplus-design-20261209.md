# loot+ 战后拾取增强设计：审查（44402d1..edfefed）

审查对象是 `git diff 44402d1 edfefed`：四个提交（c62fbb2、01e0f3d、1345a3a、edfefed）只加了 `docs/design-loot-plus-20261209.md` 一个文件，第 11 节（含 11.4）覆盖前文。设计把 loot+ 做成 `lootplus/` 包，跑在 longmove 服务进程里，和 longmove 共用 `Live`；尸体由采集器在战后窗口里去掉 `alive: true` 顺带看到；任务物品靠"第一个人捡完后谁还看到 can"来分；清理按封闭的允许名单删；副本 master loot 按武器技能、护甲、`stat_profiles.json` 打分分配。设计引用的代码我逐个核对过（行号按 edfefed 的工作树）：`LOOK_ARGS` 在 `collector/runner.py:93`，`count_full` :265、`bags_due` :288、`record.is_mob` :152（`alive is False` 不算怪）、`build_record` :331、`loot_corpses` 在 `longmove/engine.py:2742`、`_loot_begin` :1274、`_loot_tick` :1292、`Live._pace` / `sent_t` 在 `longmove/live.py:540`、主循环的锁在 `longmove/__main__.py:179-185`、travel 的状态和 `TRAVEL_STOP_S` 在 `common/travel.py`，都存在；除了 3.3 说"和 longmove `_loot_end(halt=True)` 一样"不对（第 1 条），行为和文中说的一致。第 6 节的调用量算术对得上（合计约 6,010 次/天）。没有改代码、没有调游戏和本机服务。

Watch for：第 3.3 节规定战斗 / 撤退时"原地停下"（给正在走的人发 move_to 自己的位置），而 longmove 在战斗打断拾取时并不 halt，模块 2 的大撤退明确要求别人不要 move_to，这一下会顶掉守护刚下的命令（高，confirmed）。loot+ 的调用按 2.2 全走 `Live.call`，退避时 `_pace` 在调用里睡，looter.tick 又在 longmove 的锁里串行发，一个 tick 可能拖到十秒，按旧的记录把人派进已经开打的战斗（高，confirmed）。尸体窗口在交替轮、窗口过期、视线遮挡时记录里没有尸体，Y4 会把"看不见"当成"别人捡了"（中，confirmed）。11.1 第 7 条只点名了两种值钱材料，A3 里的 Raptor Hide 售价 208 铜，A2 的包都在 8.75 银以上，而且删除顺序会先删包（中，confirmed）。11.4 把删除和蓝色拾取绑定的分配锁成演练，但物品属性读不到时走"给 Owentank"会绕过上限，FFA 下派人 loot 蓝色剩余物品也是同样的绑定（中，confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

和 longmove 共用 `Live`，loot+ 就必须照 walker 的做法用 `pace_wait` 把调用推到下一个 tick（`engine.py:1443` 的 `_held`），停人用 `call_now`，不能在锁里等。长途移动把拾取交给 loot+ 时，拒绝、出错、自己变 off 这几种情况都没写，walker 可能一直停在"loot+ 拾取中"。

战斗和大撤退时 loot+ 也应该和让位一样零调用：守护和模块 2 在那一刻接手，loot+ 的 halt 会顶掉坦克的 attack、撤退的走位。Y2 / Y3 用"loot+ 最近 5 秒没发过移动"排除自己，可 loot+ 每 3 秒补发一次 move_to，所以它正在带的人被舵手拉走时看不出来，两边会来回抢。

尸体窗口本身对守护影响很小：12-09 00–06 UTC 的采集器汇总里，满 40 的 look 只出现在 00、04、05 点（那几个小时非怪 NPC 最多 16 个，像在城里），01–03 点和 06 点一次都没满；11.1 第 2 条的两条保护让开战后最多一轮用到窗口参数。问题在 loot+ 读记录的一侧：哪些轮、哪些人的 look 带了尸体，记录里没有标记，交替轮和窗口过期会被当成尸体消失。

清理包裹的禁止名单覆盖了需求列的八类，允许名单是封闭的，N7 里的"等"不会漏删。要改的是售价分档（11.1 第 7 条只改了 A3 的两个例子）、删除前五份任务日志读不全时要整次放弃、以及按格子删除时格子已经变了的竞争。后两条在 11.4 的上限去掉之前不会真删，但必须在那之前定下来。

11.4 之后，第 2、3 阶段里最有价值的那部分（蓝色拾取绑定）只能演练，物品会留在尸体上等人分。设计要让人及时知道"待人工分配"，属性不明时按上限处理，并且不要再派人去 loot 已知是蓝色拾取绑定的剩余物品。清理一直是演练时，空格计算不能算演练里删的叠。

装备分配还不能写成确定的纯函数：拾取绑定"有人能用但提升都不大于 0"没有规定，旧的 0.5 / 1.0 门槛和 11.1 第 4 条的"> 0"并存，随机后缀的类型对照不全，死亡矿井验证表里的 Gold-flecked Gloves 按打分其实更可能给 Owenlight。

采集器新增的 quest_log / equipment / skills 读数没有接进退避（`EXTRA_READS`、`backoff_hits` 的键表），也没规定一个队员一轮最多一个额外读取；不接的话，一个队员一轮可能四次调用，超过 2 秒的 deadline，守护这一轮看不到他。调用量的估算成立，"不调 events"、"loot+ 不调 look"在设计里也处处成立。

<details>
<summary>Issues (20)</summary>

1. **战斗 / 撤退时"原地停下"抢守护和模块 2 的移动**（高，confirmed）：设计 3.3（"因为战斗 / 撤退 / 超时 / 退出而停：… move_to 自己的位置，和 longmove `_loot_end(halt=True)` 一样"）；`longmove/engine.py:1112`、`:1301` 战斗打断拾取时不 halt，`:1495`、`:1844` 只在移动结束时 halt；`collector/runner.py:575-587` 的 `pause_moves`（"the guards walk the party back now, agents should not move_to them"）；`decide/trees/tank.py:53`（坦克靠 attack 让服务器带过去）、`decide/trees/rogue.py:38`（move_to 顶掉 attack）。场景：拾取中一只怪咬上 Owenheal，坦克守护这一轮下了 attack，同一秒 loot+ 给"正在移动的队员"发 move_to 自己的位置，坦克停在原地；大撤退开始时守护按路线带人往回走，loot+ 的 move_to 把人钉住。修法：战斗、被打、撤退、travel 变 hold / released / fight 时一个调用都不发（和让位一样），只有超时、开关关掉、服务退出时才 halt，halt 只停非主力、用 `call_now`；加测试"战斗开始那个 tick loot+ 零调用"。
2. **looter.tick 在锁里串行发调用，退避时在调用里睡**（高，confirmed）：设计 2.2（"全部走 `Live.call`（退避时每人间隔 pace_s 3 秒、忙就隔 pace_s 重发一次）"）、5.1（每个队员每 tick 一个命令）；`longmove/live.py:531-546`（`pace_wait` / `_pace` 在发之前 sleep）、`:593` 起（`_send`）；`longmove/__main__.py:179-185`；walker 的做法在 `engine.py:1443-1470`（`_held` 推到下一 tick）。场景：按请求的一轮进行中采集器开始退避，这个 tick 要给四个人发 move_to，每个都在 `_pace` 里等到 3 秒，tick 拖到约 10 秒，最后几条 move_to 依据的是 10 秒前的 view；这期间有人开打，loot+ 照样把人往尸体派，顶掉守护；`/api/longmove/start` 一直等锁。没有退避时 5 次串行调用（客户端超时 5 秒）也会让一个 tick 拖长、停止检查变慢。修法：发之前 `pace_wait(m) > 0` 就留到下一个 tick，不用 `call_patient`，halt 用 `call_now`；每个调用之前确认 tick 开始以来没超过约 1.5 秒，否则剩下的留到下一 tick；测试：假 Live 退避时 looter.tick 不阻塞、不发旧 view 的命令。
3. **记录里"这一轮没看尸体"和"尸体没有 can 了"分不开**（中，confirmed）：设计 3.4 Y4、3.6、5.2（"下一份记录里（≤ 2 秒）"）、7.4（"连续 3 轮没人看到"）、11.1 第 2 条 b。场景 a：窗口里某人 look 满 40，下一轮带 `alive: true`，这一轮记录里没有尸体，Y4 判"M 看到的 can 消失"，停这一轮、120 秒不开自动轮。场景 b：舵手在战斗结束 90 秒后调 `/api/loot/run`，窗口已经关了，记录里没有 corpses，而 3.6 只说"窗口关着（`loot_window_s` 0）或旧版本"才走后备。场景 c：look 按视线过滤，M 走动时尸体被挡住。修法：记录里给每个队员标这一轮 look 是否带尸体（如 `members[m].corpse_view`），`can` / `looted` 只从带尸体的 look 里算；Y4 只认"M 这一轮看到了这具尸体，且没有 can 或 looted:true"；没有窗口数据的轮次计划冻结，不算消失；窗口外的按请求轮直接用后备并在汇总里写明。
4. **11.1 第 7 条的售价分档没落到 A1 / A2 / A3**（中，confirmed）：设计 5.4 A2、A3（"值钱的 3182 …、5785 … 放最后"）、5.3 的"值得"清单、11.1 第 7 条；`orca/item_info_cache.json`：4461 Raptor Hide 售价 208 铜，5573 / 5574 / 856 / 2657 售价 875，804 / 5576 售价 2500。场景：Owentank 要腾一格，按 A1 → A2 → A3 的顺序，删完灰色就删一个 8.75 银的 Green Leather Bag，而 4 铜的 Small Egg 还留着；照 A3 表写 `materials.json` 会把 Raptor Hide 放进普通档。11.1 第 7 条的条件"为了捡任务物品或蓝色及以上"要求清理函数知道腾格子的目的，5.3 / 5.4 里没有这个输入。修法：按缓存售价统一分档，< 100 铜的（A1、A2、A3 都算）按售价从低到高删，≥ 100 铜的进"可以卖"档，只在目的为任务物品或蓝色及以上、便宜档删完时才动；清理计划函数加 `purpose` 参数；售价读不到按 N10 不删；请 Supervisor 确认"售价 < 1 银"也管灰色和包。
5. **按格子删除时格子可能已经换了东西**（中，likely）：设计 5.4 步骤（"回复里的 `item` 必须等于计划的 id，不等就停止清理"）、7.5、N9；destroy_item 工具说明（"With from + slot … it destroys that stack … (item may then be omitted)"、"Cannot destroy … equipped items you can't take off now"）。场景：现读背包后再读五个人的任务日志，几秒里法师把一整叠水交出去、或最后一瓶水喝完，那一格换成别的东西；按 from / slot 删掉的是别的物品，回复里 item 不对时已经删了。工具说明暗示给了 from / slot 时 item 可以省，服务器不一定校验；它也暗示脱战时装着的东西能删，N9 的"destroy_item 只对背包里的东西"不成立。修法：第 2 阶段前在城里用一个灰色物品实测"from / slot 指向别的物品、item 填计划 id"会不会被拒；不拒就在同一个 tick 里 destroy 之前现读一次 inventory 核对那一格的 id 和数量（每叠多 1 次调用）；先读任务日志再读背包，两者和 destroy 之间不插别的调用；交水进行中的人（`data/trade/<m>.json`）不清理；N9 改成"永远带 inventory 给的 from / slot，从不只传 id"。
6. **N8 的五份任务日志读不全时没有规定，演练走的不是 live 的读取路径**（中，confirmed）：设计 5.4 步骤、7.4、3.5（dryrun 零调用）、11.2（清理演练攒 30 条）。场景：Owenfrost 断线或 quest_log 超时，五份只读到四份，计划照算，把他做满没交的收集物删掉（12-08 Q92 那种）。演练时零调用，"会删"的名单用的是 `party_items.json` 里最多 300 / 600 秒旧的数据，和 live 现读后的计划不是同一条路径。修法：任何一个队员没有 120 秒内的成功读数，整次清理放弃并写 skip 原因（fail closed），写成测试；演练记录里带每份输入的年龄，超过 120 秒的标 `stale_inputs`，不计进 30 条。
7. **11.4 之后，被锁住的分配和删除没有收尾**（中，confirmed）：设计 11.4、5.5 第 1 条、11.1 第 4 条（"没人能用 / 读不到数据时才给 Owentank"）、5.2（"剩余物品属于禁止名单里的类别 … 派空格最多的人去"）、5.3（"+ 删掉的整叠"）、7.2 的 `only` 列表、第 8 节表。场景 a：master loot 下蓝色拾取绑定只演练，物品留在尸体上，只有人能分，可控制台 `only` 列表里没有演练的 assign 行。场景 b：item_info 读不到，不知道品质和绑定，按 11.1 第 4 条给 Owentank，如果是蓝色拾取绑定，上限被绕过。场景 c：FFA 下第一拾取人包满，`remaining` 里是已知的蓝色拾取绑定，5.2 派别人去 loot，等于把它绑给了那个人。场景 d：清理一直演练时，空格计算把演练里"删"的叠也加回去，loot+ 以为有格子，捡、回 bags_full、再"腾空格再捡"，直到 corpse_s。修法：演练中的蓝色拾取绑定写一行"待人工分配：物品、尸体、建议给谁"并进控制台；品质或绑定不明一律按上限处理；已知蓝色及以上拾取绑定的剩余物品不派人捡，只报告；空格只加真删的叠，非任务物品的 bags_full 剩余先派有空格的人捡；第 8 节和 7.5 的第 2、3 阶段上线条件加"铁律已改"。
8. **装备分配规则有空档，验证表和规则对不上**（中，confirmed）：设计 5.5 第 4、5、7、8 条、验证表、附录 B `min_gain_bop`、11.1 第 4 条；`orca/gear_optimizer.py:46-77`、`:191`；`orca/stat_profiles.json`。场景：Cruel Barb 只有 Owentank 能用，对他没有提升，11.1 第 4 条两种情况都不是，代码不知道给谁。Gold-flecked Gloves 5195（+4 力量、+3 智力、22 护甲）按权重打分 Owenlight 5.86、Owentank 4.16、Owenheal / Owenfrost 3.0，现装备分数相同时归 Owenlight，表里写的是"Owenheal 或 Owenfrost"。修法：Supervisor 补一条"能用但提升 ≤ 0"的去向；删掉 `min_gain_bop`，`min_gain` 只管非拾取绑定；定义"10 % 以内"（以较大的提升为基数）和双手武器、戒指、饰品的"这个栏位现在的分数"；随机后缀从 master_loot 的名字和缓存里底子的名字比出后缀名，用固定的后缀名 → 属性表打分，对不上再按类型，类型表补上项链 / 戒指 / 披风 / 饰品和武器；要不要"主护甲类型优先"请 Supervisor 定；验证表改成带固定装备夹具的测试，并写明三件蓝色拾取绑定在 11.4 下是演练。
9. **采集器新读数没接进退避和"每人每轮一个额外读取"**（中，confirmed）：设计第 4 节、附录 A；`collector/runner.py:124`（`EXTRA_READS`）、`:395`（`read_one` 的 out）、`:623-633`（`backoff_hits` 只看 look / status / wide / quest / bags）、`:288-306`（`bags_due` 的 skip）。场景：quest_log 回 "Too many open files"，退避不开始；退避中新读数不被放慢；同一轮背包轮到 Owenlight、quest_log 也轮到他，他这一轮 look + status + inventory + quest_log 四次调用，超过 2 秒的 deadline，look 也算超时，守护这一轮看不到他。现有的 `quest`（只看 NPC 的 look）和新的 `quests_s` 也容易混。修法：新读数用不同的键（如 `qlog`、`equip`、`skills`），加进 `EXTRA_READS`、`read_one`、`backoff_hits`、超时占位；宽 look、NPC look、背包和三种新读数共用一个 skip 集合，一人一轮最多一个，写明先后；第 0 阶段量一次这三种调用的耗时；加对应测试。
10. **loot+ 正在带的人被舵手拉走时看不出来**（中，confirmed）：设计 3.4 Y2 / Y3（"loot+ 和 longmove 最近 5 秒都没给主力发过移动"）、3.7（`resend_s` 3）。场景：loot+ 带主力陪 Owenheal 去尸体，舵手给主力 move_to 去下一个点；因为 loot+ 3 秒前刚补发过，Y2 不算，loot+ 3 秒后再补发一次把主力拉回来，两边来回抢。修法：loot+ 记下给每个人的目标点，这个人连续两份记录在远离目标（距离增加 ≥ 2 码）或停在目标外而 loot+ 没让他停，就算让位迹象；补"陪走中舵手反向移动主力"的测试。
11. **长途移动交给 loot+ 的握手没写失败情况**（中，confirmed）：设计 3.1 第 2 条、3.3、11.1 第 1 条。场景：walker 调 `start_run` 时 loot+ 正被 hold、在让位、在退避，或刚因连续出错 3 次变成 off，这一轮被拒或永远不结束，walker 停在"loot+ 拾取中"。修法：`start_run` 返回接受与否，不接受时 walker 照旧自己捡；walker 自己按 `loot_max_s` 加几秒结束等待；loot+ 变 off 时结束当前轮并告诉 walker；每种拒绝一条测试。
12. **第 0 阶段记录的几处细节没定**（低，likely）：设计 3.6、11.1 第 2 条、第 4 节；`collector/runner.py:526-527`（`self.fighting` 把读不到的人算在打）、`collector/record.py:246`（`party_sightings` 不看 alive）、`collector/sightings.py:228`。场景：用 `self.combat` 判"全队脱战"会在有人读不到时开窗口；窗口里死去的队员以 alive:false 的 player 出现在别人的 look 里，他的 `seen_by` / `cast_seen` 和现在不同；每轮的 look 也喂视野缓存，五个人的 can 轮流覆盖同一具尸体，后备数据更乱。修法：窗口用 `self.fighting` 为空作为"全队脱战"；交替按每个队员算、每个新窗口重置、持续到窗口结束；`party_sightings` 跳过 alive:false 或写进说明；第 0 阶段实地确认带 `reaction` 过滤的 look 会返回尸体、`inventory.containers` 的形状，写明死掉的敌对 NPC（kind npc）进不进 corpses。
13. **"守护最后一个动作"从文件里读不到**（低，confirmed）：设计 3.4 Y3；`data/decisions/Owenblade.json`（大部分轮 `action: null`）、`decide/trees/shared.py:53`（服务器 follow 一次管很多轮）。场景：Owenheal 按 3 秒前发的 follow 往主力走，文件里这一轮是 null，Y3 误判成被别人移动，让位 30 秒。修法：loot+ 每 tick 记下每个守护最近 5 秒的非空动作（按 seq），用这段历史判断。
14. **模块 2 输出的新鲜度和 travel 的 error 状态**（低，confirmed）：设计 3.2 第 2、4 条、3.7；`longmove/live.py:314-321`（`compose` 只按 5 秒过滤，不返回 age）、`common/travel.py` 的 `off()`（state "error"）。场景：3.2 要求 ≤ 3 秒，现有接口拿不到；travel 出错时是 "error"，不在设计列的五种里；"上次撤退结束已过 5 秒"、"最近 60 秒有过大撤退"只在内存里，服务重启后丢失。修法：加一个返回原始 party 的读取或接受 5 秒；travel 只认等于 `idle`；重启后的头 60 秒按"刚撤退过"处理。
15. **自动变 off 的语义没写**（低，confirmed）：设计 11.1 第 1 条、3.5。场景：loot+ 连续出错 3 次变 off，之后配置文件改了一个别的键，按 3.5 重读后又恢复成 live；或者正在走的人没人管。修法：写明变 off 后只有服务重启（或 `mode` 键本身改变）才恢复；变 off 前先结束当前轮，按本审查第 1 条的规则（只停非主力、用 `call_now`）停下正在走的人。
16. **让位期间零调用的边角**（低，confirmed）：设计 3.4、2.2（新物品的 item_info）、3.1 第 1 条。场景：排队中的 item_info 在让位期间照发；舵手在 Y2 / Y3 让位期间调 `/api/loot/run`，设计没说是否开始；`Walker.start` 触发的 stop 要不要 halt 没写。修法：让位期间什么都不发，包括 item_info；`run` 请求清掉 Y2–Y4、不清别人的 Y1；longmove start 引起的停止不 halt，交给 longmove。
17. **随机后缀靠名字里的 "of the" 判断**（低，likely）：设计 5.5 第 7 条。场景：底子名字本身带 "of the" 的物品（如 1729 Gunnysack of the Night Watch 这种命名）被当成随机后缀，拾取绑定的就不按打分分配。修法：master_loot 的名字和缓存里底子的名字不同才算后缀。
18. **非装备一律给 Owentank，兜底和"坦克不拿双手武器"冲突**（低，confirmed）：设计 5.5 第 1、6 条、11.1 第 4 条；快照里 Owentank 3/54、12-08 包裹低 13 次（设计第 1 节）。场景：副本里非装备的绿色以上（宝石、配方、箱子）都给包最满的人，loot_assign 回包满；没人能用的双手武器兜底给 Owentank，字面上违反"坦克永远不拿双手武器"。修法：非装备给空格最多的人；双手武器的兜底给 Owenlight 或留在尸体上报告。
19. **日志行和控制台的缺口**（低，confirmed）：设计 7.1、7.2；`heal-guard-app/renderer/renderer.js:813`（`format` 按 daemon 分派，没有 lootplus 分支会落到 `formatGuard`）、`heal-guard-app/test/check.js:152`、`:160`（真实日志的文件表和 longmove 的过滤写死）。场景：11.x 新加的内容（自动变 off、"可以卖"、陪走中被打的次数和延迟、11.4 的演练原因）在 7.1 的表里没有对应行或字段；check.js 不读 `lootplus.jsonl`，"每种行都有格式"只靠手写用例。修法：7.1 补这些字段；`format` 加 `lootplus` 分支；check.js 把 `lootplus.jsonl` 和 main.js 同样的 `only` 加进真实日志循环；lootplus 行统一用 `loot` 作判别键，避开 `started` / `stopped` / `exit` / `summary` 这些通用分支会认的键。
20. **交水和拾取撞在一起**（低，likely）：`decide/trade.py` 的说明（`data/trade/<m>.json`，交水在脱战后进行）。场景：法师正在给 Owenheal 交水，loot+ 把其中一个人派去 20 码外的尸体，交易超时取消，法师守护之后重来。修法：`data/trade` 里状态还在进行中（opening / offered / accepted / seen / opened）的人不派、不清理。

</details>

<details>
<summary>前文按第 11 节必须改的地方（写代码时容易照旧写错）</summary>

0 节第 6 条和 5.4 的 A3 表还写着 3182 Spider's Silk、5785 Thick Murloc Scale "放最后删"，11.1 第 7 条已经把售价 ≥ 1 银的材料移出普通允许名单；照表写 `materials.json` 还会把 4461 Raptor Hide（208 铜）放进普通档（第 4 条）。5.3 的"剩下的东西值得才腾空格再捡"清单包括绿色装备、布、宝石、药水、食物、水、卷轴、配方，而 ≥ 1 银的那一档只能为任务物品和蓝色及以上动用；在 11.4 之下这一段在 live 里根本不会删东西。

0 节第 7 条"拿不准就给 Owentank"、5.5 第 4 条的 0.5 门槛、第 5 条（≥ 1.0、和第二名差 10 %）、第 7 条（后缀拾取绑定算拿不准）、第 8 条的"拿不准"定义、附录 B 的 `min_gain_bop` 1.0，都被 11.1 第 4 条改写：拾取绑定只要有人能用且提升 > 0 就给，10 % 以内给这一栏现在分数低的人，再平按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank，后缀的拾取绑定按类型给，只有没人能用或读不到数据才给 Owentank 写 `unsure`。验证表 Cruel Barb 一行的"否则拿不准 → 也是 Owentank + 报告"要按新规则改，三件蓝色拾取绑定在 11.4 下都只能演练。

3.5 的"实际级别 = mode 和部分里更低的那个"要再加 11.4 的硬上限：删除和蓝色及以上拾取绑定的 loot_assign / loot_roll 最高 `dryrun`，日志写原因；0 节第 9 条"每个部分可以单独演练或开"对这两类不再成立。

3.6 的窗口说明（"战斗结束后 90 秒内，每轮 look 去掉 alive"）要加 11.1 第 2 条的两条保护：只在全队脱战时生效、有人开打下一轮就恢复；某轮满 40 个后改成一轮去掉、一轮带上交替。

2.1 / 2.2 的出错处理要加 11.1 第 1 条：连续出错 3 次自己变 off（只在内存里）。

第 8 节表里 1a"跑一天"改成满 50 场战斗或 3 小时；第 2 阶段"先 clear: dryrun 一天"和 7.5 的"Supervisor 看过一天的名单"改成攒到 30 条"会删"，并且第 2、3 阶段开 live 前要等铁律改过（11.4）。

7.1 的汇总行要按 11.2 带任务进度（`Owenheal Murloc Head（Q559 4→5/10）`），`wait_s` > 0 时 `/api/loot/run` 的回复里带这行文本；stats / 汇总要记 11.1 第 9 条的"陪走中有人被打"的次数和延迟；汇总要列 11.1 第 7 条的"可以卖"。

5.6 的 roll id 是否五人通用放进 1b / 第三阶段的试验清单，验证前 `roll_answer` 保持关（11.2）。第 10 节第 4、7 条括号里的默认答案已被 11.1 第 4、7 条否掉，写代码时不要按括号里的做。第 9 节的测试计划要加 11.4 的上限测试、11.1 第 1 条的自动变 off、11.1 第 2 条的窗口保护和 11.1 第 7 条的分档。

</details>

<details>
<summary>Details</summary>

## 停下和让位：loot+ 与守护、模块 2、舵手抢同一个角色

3.3 把停下分成两类：让位时一个命令都不发，战斗 / 撤退 / 超时 / 退出时给正在走的人发 move_to 自己的位置，并说这和 longmove 的 `_loot_end(halt=True)` 一样。longmove 的实际做法不是这样。`engine.py:1112` 在暂停原因出现时 `_loot_end(now, f"interrupted: {key}")`，`:1301` 有人被打时 `_loot_end(now, "attacked: …")`，两处都没有 halt；`halt=True` 只出现在 `:1495`（移动结束）和 `:1844`（abort），而且只停非主力的拾取人。战斗一开始，守护按同一份记录下命令：坦克守护靠 attack 让服务器带他过去（`tank.py:53`），move_to 会顶掉 attack（`rogue.py:38` 的说明）。loot+ 在同一秒给坦克发 move_to 自己的位置，坦克就停住了。大撤退更直接：采集器的 `/api/party` 在撤退时给 `pause_moves: true`，说明写的是"the guards walk the party back now, agents should not move_to them"（`runner.py:575-587`）。

```
 t=0  记录：Owenheal 被打            守护：坦克 attack → 服务器带坦克走
 t=0.3                               loot+：3.3 战斗停止 → move_to(坦克自己的位置)
 t=0.3 之后                          坦克的 attack 被顶掉，站在原地（下一轮守护才可能重发）
```

所以战斗和撤退应该和让位一样零调用。超时、开关关掉、服务退出时 halt 是对的，那时没有别人接手。

让位迹象 Y2 / Y3 都用"loot+ 和 longmove 最近 5 秒没给他发过移动"来排除自己的移动，而 3.7 规定每 3 秒补发一次。loot+ 正在带主力陪走、或正在派 Owenblade 去尸体时，舵手对同一个人的 move_to 被这个条件吞掉，loot+ 3 秒后再补发，人被拉回来。这就是需求里"给舵手让位"要防的场面。loot+ 知道自己给每个人的目标点，偏离目标是很便宜的信号。

Y3 还要"守护最后一个动作不是 move / follow"。`data/decisions/<角色>.json` 每轮重写，只有这一轮的动作，大部分轮是 `action: null`（现在的 Owenblade.json 就是）；跟随走的是服务器的 follow，一次 follow 管很多轮（`shared.py:53`）。读文件拿到的"最后一个动作"多半是 null，Y3 会误判，loot+ 让位 30 秒。这个方向是安全的，但会让自动轮很少跑成。

让位期间零调用还有几个没写的边角：新物品的 item_info 会不会在让位时照发；舵手在 Y2 / Y3 期间调 `/api/loot/run` 算不算解除；`Walker.start` 调 `looter.stop` 时要不要 halt。交水（`decide/trade.py`）也在脱战后进行，`data/trade/<m>.json` 能看出谁在交易，loot+ 把其中一个人带走会让交易超时。

## longmove 宿主里的阻塞和握手

2.2 规定所有调用都走 `Live.call`，退避时"每人间隔 pace_s 3 秒、忙就隔 pace_s 重发一次"。`Live._send` 在发之前调 `_pace`，`_pace` 用 `pace_wait` 算出要等多久，然后在调用里 sleep（`live.py:531-546`）；"忙就重发"是 `call_patient` 的行为，也在调用里睡。looter.tick 在 `__main__.py:179` 的同一个 `with lock` 里跑，每个队员一个命令，五个人串行。walker 早就为这个写了 `_held` / `_held_of`（`engine.py:1443-1470`）：调用会被 pace 挡住时留到下一个 tick，停主力用 `call_now` 不受 pace 限制（Supervisor msg_931eb11493bf）。loot+ 不照做的话，退避中的一个 tick 能拖到十秒左右，后面的命令都按 tick 开始时的记录发，停止检查也晚十秒。退避在 3.2 第 6 条里只挡住自动轮，按请求的轮和轮中途开始的退避都会走到这条路上。

长途移动交给 loot+ 时（3.1 第 2 条），walker 进入"loot+ 拾取中"等这一轮结束。loot+ 可能不接（被 hold、在让位、在退避、已经变 off），也可能接了但这一轮因为 tick 一直出错而结束不了；11.1 第 1 条的自动变 off 也没说要不要结束当前轮、通知 walker。walker 需要自己的超时和"loot+ 不接就自己捡"的退路。

3.2 第 2 条要求模块 2 的输出 ≤ 3 秒，`compose` 只拿 `snapshot_max_age_s`（默认 5 秒）过滤，不把 age 交出来（`live.py:314-321`）。travel 出错时状态是 "error"（`common/travel.py` 的 `off()`），设计列的状态里没有它，实现时要只认 `idle`。

## 尸体窗口：守护看到的怪、"全队脱战"、交替状态机

窗口对守护的影响有实际数据可看。采集器 12-09 00:00–06:15 UTC 的分钟汇总里，01、02、03、06 点满 40 个的 look 是 0；00 点 187 次、05 点 2,819 次、04 点 16,570 次，这几个小时的 `look_full_npcs_max` 都是 16，像是在城里。11.1 第 2 条 a 让开战后最多一轮用窗口参数：每轮开始时按上一份记录决定参数，开战的那一轮带着窗口参数发出，下一轮恢复。条件里的"全队脱战"应该用采集器自己的 `self.fighting`（`runner.py:526-527`，读不到的人也算在打），不能用 `self.combat`（读不到的人不算）。

交替状态机要补三件事：按每个队员的 look 算还是全队一起切（建议按队员，LOOK_ARGS 本来就是每人一次调用）；新窗口开始时重置；持续到窗口结束为止。

真正的漏洞在读的一侧。记录只有 `corpses` 和每具尸体的 `can` / `looted` / `seen_by`，没有"这一轮谁的 look 带了尸体"。交替轮里所有人都带 `alive: true`，记录里一具尸体也没有；窗口在 90 秒后过期时也一样；look 按视线过滤，人走动时尸体会被挡住。Y4、"之后的人在下一份记录里还看到 can"、"连续 3 轮没人看到就放弃"三处都会把"没看"当成"没有"。按请求的轮（3.1 第 1 条）没有时间限制，舵手在 90 秒后调 run，记录里没有尸体，3.6 又只在 `loot_window_s` 为 0 或采集器是旧版本时才说用后备。

窗口开着时还有两处不是"只多 corpses"：死去的队员会以 alive:false 的 player 出现在别人的 look 里，`party_sightings`（`record.py:246`）不看 alive，他的 `seen_by` / `cast_seen` 会变；每轮的 look 也喂视野缓存（`sightings.py:228`），五个人的 can 轮流覆盖同一具尸体，后备数据反而更乱。另外 LOOK_ARGS 带 `reaction` 过滤，尸体是否还带 reaction 没人验证过，longmove 的拾取 look 只用 `kinds: ["creature"]`。

## 清理包裹：名单、售价分档、删除竞争

需求列的八类都有禁止项（N1–N6、N8），文中引用的缓存属性我逐个对过；818、1529、3864、5500、7971、5060、4496、857、3352 不在 orca 缓存里，由 N5 / N7 的 id 表和 N10 兜住。

售价分档没跟上 11.1 第 7 条。缓存里 A3 的 4461 Raptor Hide 售价 208 铜，A2 的四种 8 格包都是 875 铜，10 格的 804 / 5576 是 2,500 铜。删除顺序是 A1 → A2 → A3，所以腾一格时会先删一个 8.75 银的包，再删 4 铜的 6889 Small Egg。Supervisor 的理由是"金币现在很紧"，这个顺序和理由相反。11.1 第 7 条的条件"为了捡任务物品或蓝色及以上"也需要清理计划知道这次为什么要腾格子：捡之前的空格检查是在不知道尸体上有什么的时候做的（look 不列尸体里的物品），只有"自己那份任务物品"和 bags_full 之后的 `remaining` 能说出目的。

删除竞争：步骤是现读这个人的背包，再读五个人的任务日志，再按 from / slot 一叠一叠删。读任务日志的几秒里，法师可能把一整叠水交出去（交水是 `whole` 一整叠），最后一瓶水也可能喝完，那一格就会换成别的东西。工具说明写的是"With from + slot … it destroys that stack, not the first one with the id (item may then be omitted)"，没说 item 和格子不一致时会拒绝。设计的"回复里的 item 必须等于计划的 id"在删完之后才查。同一段说明还写着"Cannot destroy … equipped items you can't take off now"，意思是脱战时装着的东西能删，N9 括号里的理由不成立，安全只能靠永远带 inventory 给的 from / slot。

N8 依赖五份任务日志都在。设计没写其中一份读不到时怎么办；只有一种安全的答案，就是整次不删。演练时零调用，"会删"的名单用的是 `party_items.json` 里背包最多 300 秒、任务最多 600 秒旧的数据，live 用的是现读，Supervisor 审的 30 条演练记录验证不了 live 的那条路径，至少要在记录里带上数据年龄。

## 11.4 铁律上限之后还缺的流程

11.4 把删除和蓝色及以上拾取绑定的 loot_assign / loot_roll 锁在演练。第 2 阶段在铁律改之前只会写"会删"，第 3 阶段在 master loot 下，蓝色拾取绑定会留在尸体上等人手动分。设计要让人马上知道，可 7.2 的 `only` 列表里只有 `unsure`，没有演练的 `assign` 行。

上限的判断靠品质和绑定。11.1 第 4 条在"读不到数据"时给 Owentank 并写 `unsure`；master_loot 只给 `{slot, id, name, count}`，item_info 读不到时不知道品质和绑定，这条兜底就绕过了上限。物品属性不明时必须按上限处理。

同样的绑定也能通过 `loot` 发生：FFA 下第一拾取人包满，`remaining` 里列着一件蓝色拾取绑定，5.2 规定"剩余物品属于禁止名单里的类别就派空格最多的人去"，那个人一 loot 就绑上了。11.4 只点了 loot_assign / loot_roll 两个工具。

清理一直演练时，5.3 的空格公式"+ 删掉的整叠"必须只算真删的；把演练里的叠也加回去，loot+ 会以为有格子，去捡，回 bags_full，再按 5.3"腾空格再捡一次"，绕到 `corpse_s` 才放弃。"他原来没有的物品 id 算一格"在已有的那叠已经满了时也会少算，好在 bags_full 回复会纠正。FFA 下非任务物品的剩余别人也能捡，先派有空格的人比删东西更好，也不受 11.4 影响。任务物品是每人一份，只能给他本人腾格子。

## master loot 的分配规则

11.1 第 4 条只给了两种情况：有人能用且提升 > 0，或者没人能用 / 读不到数据。"有人能用但提升都 ≤ 0"没有去向，Cruel Barb 正是这样：只有 Owentank 练了剑，对他没提升时代码不知道给谁。5.5 第 4 条（> 0.5）、第 5 条（≥ 1.0）和附录 B 的 `min_gain_bop` 1.0 还在，照附录写配置会把 11.1 第 4 条的"> 0"改回 1.0。"10 % 以内"没说以谁为基数；双手武器的"这个栏位现在的分数"应该是主手加副手，戒指和饰品应该是两个里低的那个，这些都要写死，纯函数才是确定的。

随机后缀的类型对照只列了布、皮、锁甲、盾，"智力 / 敏捷 / 力量 / 防御"在 master_loot 里看不到；项链、戒指、披风、饰品（护甲 subclass 0）和武器没有对照；锁甲和盾给 Owenlight，坦克一件都拿不到。master_loot 的 `name` 应该带着后缀名，和缓存里底子的名字一比就能拿到后缀名，后缀名到属性是固定的一张表（of the Monkey、of the Eagle、of the Bear……），这样后缀物品也能照常打分。用"名字里有 of the"判断是不是后缀，会把底子名字就带 "of the" 的物品误判。

验证表按 `stat_profiles.json` 和缓存算：Gold-flecked Gloves 5195 是 +4 力量、+3 智力、22 护甲，新物品分数 Owenlight 5.86（4 × 1.0 + 3 × 0.4 + 22 × 0.03）、Owentank 4.16、Owenheal 和 Owenfrost 都是 3.0、Owenblade 2.64。五个人都能穿布，现装备分数相近时提升最大的是 Owenlight，表里的"Owenheal 或 Owenfrost"是 issue 文件里人的判断，不是规则的结果。要么加一条"主护甲类型优先"，要么改表；无论哪种，表要带固定的现装备夹具才能写成测试。Emberstone Staff 和 Cruel Barb 不在 orca 缓存里，测试也要自带它们的属性。Smite's Mighty Hammer 7230 的结果（Owenlight，坦克因双手排除）和规则一致。

5.5 第 1 条把非装备都给 Owentank，可他是包最满的人（快照 3/54，12-08 包裹低 13 次）；没人能用的双手武器按 11.1 第 4 条兜底给他，字面上和"坦克永远不拿双手武器"冲突。

## 采集器的新读数和调用量

第 4 节给采集器加 quest_log（600 秒）、equipment（1,800 秒）、skills（6 小时）三种读数，"像包裹读数一样"。包裹读数能工作，靠的是几处代码：它在 `EXTRA_READS` 里（退避时被放慢，`runner.py:124`），`read_one` 的结果里有它的键（`:395`），`backoff_hits` 会看它的错误（`:628` 的键表），`bags_due` 跳过宽 look 和 NPC look 的人（"a fourth call in a row"，`:288`）。新读数一处都没提。现在 `collector/config.json` 的 `status_s` 是 1，每人每轮已经是 look + status 两次；同一个人再叠背包和 quest_log 就是四次，deadline 只有 2 秒，读不完时这个人整轮的 look 都算超时，守护这一轮看不到他。键名也要避开现有的 `quest`（只看 NPC 的 look、`quest_look_s`、`quest_due`）。

调用量我按表重算过：2,260 + 2,280 + 20 + 340 + 60 + 60 + 10 + 980 = 6,010 次/天，约 0.07 次/秒，是采集器每天约 110 万次的 0.5 % 左右。设计里没有一处调 events；loot+ 自己的读取只有删除前的 inventory / quest_log、新物品的 item_info、过期的 equipment、必要时的 party，都是跟着动作的读取，loot+ 不调 look，委托模式下 walker 原来的那次 look 也省掉了。

## 工具说明对照

loot、loot_assign、loot_roll、set_loot_method、party、quest_log、item_info 的字段和限制，设计都理解对了（写代码时注意 item_info 的 `class` 是字符串，`subclass_id` / `quality_id` 才是整数）。和工具说明不一致的有三处：destroy_item 的说明暗示脱战时能删装着的东西（第 5 条）；inventory 的 `containers` 没有给形状，`party_items.json` 里的 `{container, id, size}` 是假设（第 12 条），而 equipment 的回复里有 `bags`，可以直接拿到装着的包；第 4 节说 `usable_by_you` "不查熟练度"，工具说明写的是会查（`gear_optimizer.py:42` 的注释说不查），这句理由应改成"未验证"。

## 日志和控制台

`renderer.js:813` 的 `format` 按 daemon 分派，lootplus 行要有自己的分支，否则落到 `formatGuard`。`check.js:152` 读真实日志的文件表是写死的，`:160` 对 longmove 只放 backoff 行，也写死；不把 `lootplus.jsonl` 和同样的 `only` 加进去，"每种行都有格式"只靠手写用例。`format` 的通用分支会认 `round_error`、`exit`、`interrupted`、`stopped`，lootplus 行要避开这些键（设计已经提到 `started`）。11.x 新加的内容在 7.1 的表里还没有行或字段：自动变 off、"可以卖"、陪走中被打的次数和延迟、11.4 的演练原因。

</details>

<details>
<summary>File map</summary>

审查的文件：`docs/design-loot-plus-20261209.md`（`git diff 44402d1 edfefed`，485 + 6 行，只有这一个文件）。

对照读过的代码和数据（只读）：`collector/runner.py`（LOOK_ARGS :93、EXTRA_READS :124、count_full :265、bags_due :288、read_one :391、round :424、fighting :526、party_state / pause_moves :572-587、backoff_hits :623）、`collector/record.py`（is_mob :152、party_sightings :246、build_record :331）、`collector/sightings.py`（entry_of :69、category :80、add_round :228）、`collector/config.json`、`longmove/engine.py`（_loot_begin :1274、_loot_tick :1292、_loot_end :1360、_held :1443、loot_corpses :2742、loot_result :2788）、`longmove/live.py`（compose :314、view :510、pace_wait :531、_pace :540、call :561、_send :593）、`longmove/__main__.py`（主循环 :179-185）、`longmove/http.py`（Host / Origin 检查、start 在锁里）、`longmove/config.py`、`common/travel.py`、`decide/trees/shared.py`、`decide/trees/tank.py`、`decide/trees/rogue.py`、`decide/trade.py`、`data/decisions/Owenblade.json`、`data/guards/Owentank.json`、`heal-guard-app/main.js:507`、`renderer/renderer.js`、`test/check.js`、`orca/gear_optimizer.py`、`orca/stat_profiles.json`、`orca/item_info_cache.json`、`orca/issue-dm-loot-20261208.json`、`AppData/Local/Temp/loot_tool_help.json`、`logs/collector.jsonl`（12-09 的分钟汇总）。

完整改动：`git -C C:\Users\Administrator\Desktop\wow-lootplus diff 44402d1 edfefed`。

</details>

VERDICT: NEEDS_CHANGES
