# 坦克 G1 上线 15 码：更危险的怪打治疗时接过锁定，6 码外的走过去

评审范围是 `git diff ccd147c b31342d`：396fe0a 把分支上审过的 6 码版本 G1 搬到 main + G2 上，b31342d 按评分表把 `OUTRANK_YD` 改成 15 码。b31342d 还加了实现者自己的两项选择：6 码外的候选只在 `walk_clear`（G2 的不惊怪检查）成立时才接；接过以后，远处目标决策表新的第一行 `outranked` 让坦克当轮 attack 走过去，不经过副本等待、`coming` 和 4 秒的 `other_wait`。decide 893 条测试通过，行尾没变；场景和变异都在仓库外的临时副本里用测试自带的 `Sim` 跑。主要问题在"马上过去"：一只还在跑过来的怪也会触发它，副本拉怪时坦克会走出去迎怪，这是用户 12-06 的规则禁止的，评分表的决定只放宽了距离。

**Watch for**：(1) 副本拉怪时，一只以治疗为目标、从 14 码外跑过来的更高级精英，让坦克当轮放下身边的锁定走出去（中，confirmed，Sim 复现）；(2) `outrank` 标记在锁定的整个生命期里有效，`outranked` 行不再查它是否还在打受保护的队员、是否还在 15 码内（低，confirmed）；(3) 几只候选同时成立时先比等级，坦克会离开 3 码内打治疗的怪，走去 14 码外打法师的那只（低，confirmed，likely 少见）；(4) 角色文档还有两处"分支上准备、未定 / 近战距离内"的旧说法（低，confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

换锁的条件没有变：50% 血线、稀有算精英一档、同品级高 2 级、锁定剩 20% 以下先打死、Taunt 可用才换，变的只是 `OUTRANK_YD`。6 码时新锁定总在近战距离内，换锁不带来走位；15 码时 6–15 码的候选要走过去，所以实现者加了 `walk_clear` 门槛和 `outranked` 行。评分表里提到的 Gnomeregan 21:21 那只在 21 码外，15 码仍然够不着它。

评分表写的是"坦克改锁并嘲讽；距离条件由 6 码放宽到 15 码"，Taunt 只有 5 码，所以对一只站着打治疗的怪，走过去包含在决定里。一只正在跑过来的怪自己会到，用户 12-06 的"拉怪的时候，等怪自己过来"定的就是这种情形，`outranked` 行对它也马上走。6 码外只接"没在靠近"的候选就能修好，`S.fleeing` 每轮记的轨迹够用。

`outranked` 行只看 `outrank` 标记和 `walk_clear`。标记在换锁时打上，锁定结束才消失，所以第一次 attack 被拒、或撤退把攻击停掉之后，坦克照样马上走向这只怪，哪怕它已经在 25 码外打满血的骑士。

15 码带来两个 6 码时没有的代价。几只候选同时成立时，排序不看谁近、打的是谁，坦克可能离开正在打治疗的那只。换锁当轮的 attack 没发出去、而 `walk_clear` 随后不成立时，坦克停在 `in_instance`，focus 标记却留在新锁定上，法师既不解救治疗也不羊它；测试把这种停住写成了期望。

`walk_clear` 只查直线、只按字面 15 码、只看 look 里出现的怪。cmangos 默认公式下同级怪的仇恨半径约 20 码，所以通过检查不等于不会招惹。这个常量规则 1 和 G2 也在用，改不改要用户定。

线上开关设置下，G1 与 G2、`next_in_fight`、`on_healer`、治疗读不到位置的计时、`attack_stale` 之间没有发现问题。打开 `heal_reach` 后，`outranked` 行排在 `healer_far` 前面，打低血队员的 G1 锁定会绕过 30 码限制。

前两轮 G1 评审的未决项在 main 上没变，文档和代码一致。角色文档有两处旧说法；README 3a 和角色文档把新加的走位选择写在"用户说照原来的取值"下面。测试钉住了 15 码、`walk_clear` 和当轮 attack，没有钉住靠近中的候选、标记重查、多候选时的距离和几个边界值。

<details>
<summary>Issues (8)</summary>

1. **拉怪时走出去迎跑过来的怪**（中，confirmed）— `decide/trees/tank.py:489`、`:892-897`、`:948`：副本里 A（精英 25）在坦克 2 码处打坦克，B（精英 29）以治疗为目标从 20 码跑过来；B 到 14 码那一轮，坦克就 attack B 走出去（6 码版本等 B 到 2 码才换）。修法：`outranking` 对 6 码外的候选再要求"2 秒内靠近坦克不到 `COMING_MIN_YD`"（用 `memory["flee"]["track"]`），靠近中的等它进 6 码；或者把"跑过来的也迎上去"作为越过 12-06 规则的问题单独交用户确认。加一条拉怪测试。
2. **`outranked` 行不重查 G1 条件**（低，confirmed）— `tank.py:897`、`:509`：G1 的 attack 被拒，或撤退 `stop_attack` 之后，B 在 25 / 20 码外打满血的骑士，坦克在副本里当轮走过去（没有标记时是 `in_instance` 两轮再 G2）；撤退结束、怪追过来时，`in_instance` 本该等它们。修法：这一行加 `endangered(c, victim(lock(c)))` 和 `c.flags["yd"] <= OUTRANK_YD`，`learn()` 里 attack 在锁定上受理后清掉标记；补两条测试。
3. **多候选时离开近处打治疗的怪**（低，confirmed；likely 少见）— `tank.py:492`：C（精英 27）在 3 码处打治疗，B（精英 29）在 14 码外打 40% 的法师，锁定是 A（精英 25）。G1 选 B 走开，C 比 B 低，之后也抢不回锁定。修法：排序先放 6 码内的候选（`(dist > TAUNT_REACH_YD, -rank, -level, dist, id)`），或者先放打治疗的；加测试。
4. **没走成时 focus 压住法师**（低，confirmed；频率 possible）— `tank.py:582`、`decide/trees/mage.py:1214`、`decide/tests/test_tank.py:434`：`outranked` 当轮的 attack 被拒，下一轮 B 附近出现闲怪，坦克一直停在 `in_instance`。B 在打治疗，但它是 focus，法师不解救也不羊；旧锁定 A 转去打治疗也没人嘲讽。修法：远处的 G1 锁定在 `outranked` 行不再成立、坦克又没打上它时，把锁定交回规则 1（用一个新的结束原因），或者至少这时不发 focus；写进文档。
5. **`heal_reach` 打开时绕过 30 码限制**（低，confirmed；开关线上关着）— `tank.py:948` 排在 `:959` 前：大陆上治疗在坦克身后 45 码，B 在前方 12 码打 40% 的法师，坦克当轮走过去；没有标记时是 `coming` 两轮，然后 `healer_far` 一直等。修法：`outranked` 行加 `on_healer(c) or not healer_far(c)`；或者在 `decide/README.md:404`（第 11 条第 8 行）和 3a 写明 G1 不受这条限制。
6. **`walk_clear` 的 15 码小于仇恨半径**（低，likely）— `tank.py:880-889`：G1 的 6–15 码走位靠它判断不惊怪。一只闲怪在 B 16–19 码外，检查放行，坦克走到 B 身边就进了同级怪约 20 码的仇恨半径（cmangos 默认公式，这台服务器的仇恨倍率没查）。修法：交用户定是否给 G1 的走位用更大的半径（例如 20 码），不动规则 1 / G2 的 `PICK_IDLE_YD`；不改就在 README 3a 和角色文档 G1 段落注明 15 码小于同级怪的仇恨半径。
7. **文档旧说法和归属**（低，confirmed）— `决策树/Owentank-坦克-决策树.md:36`（"分支上准备，未定"）、`:192`（"分支上准备，等用户答复……而且在近战距离内时换"）；`decide/README.md:379` 和角色文档 `:53` 把"6–15 码的不惊怪检查和马上过去"写在"用户按评分表上线时说照原来的取值"下面。修法：改掉两处旧说法；把"用户确认照原值（50%、稀有算精英）"和"实现者新定、用户未确认（不惊怪检查；马上过去，越过 12-06 的副本等待和 4 秒等待）"分开写。
8. **边界值和关键场景没有测试**（低，confirmed）— `test_tank.py:369`、`:384`、`:397`：把 `tank.py:488` 的 `<= OUTRANK_YD`、`:489` 的 `<= TAUNT_REACH_YD` 改成 `<`，或把 `:463` 的 `< OUTRANK_HP` 改成 `<=`，test_tank 112 条都还能过。修法：加恰好 15 码、恰好 6 码（附近有闲怪）、恰好 50% 的用例，并给第 1–5 条各加一个场景。

</details>

<details>
<summary>Details</summary>

### 拉怪时，坦克走出去迎一只正在跑过来的怪

怪的 `attacking` 取自它在 look 里的目标（`collector/record.py:203`），所以一只已经选中治疗、还在跑的怪，在 G1 看来就是"在打 Owenheal"。`outranking`（`tank.py:479-492`）只要它在 15 码内、`walk_clear` 成立、比锁定更危险，就接过锁定；远处目标表第一行 `outranked`（`:948`）排在 `in_instance` 之前，当轮 attack。`Sim` 场景（地图 34，治疗在坦克身后 5 码，B 每轮跑近 4–6 码）：

```
B 离坦克          20 码      14 码                      10 码   6 码    2 码
b31342d           锁 A       锁 B far_lock/outranked    chase   chase   taunt B
                             attack B（A 以 outranked 结束）
OUTRANK_YD = 6    锁 A       锁 A                       锁 A    锁 A    锁 B attack B
建议的修法        锁 A       锁 A                       锁 A    锁 A    锁 B attack B
```

`Sim` 不移动坦克。在游戏里服务器带坦克朝 B 走，两者在队伍选好的位置前方几码处碰上，A 跟在后面。用户 2026-12-06 的规则针对的就是这种情况："在副本中，拉怪的时候，等怪自己过来，tank不要走上去"。评分表第 2 条只写了"改锁并嘲讽；距离条件由 6 码放宽到 15 码"。对一只站着打治疗的怪，要嘲讽就得走过去，这层意思包含在决定里；对一只自己会过来的怪，走过去不是嘲讽的前提，决定里没有这层意思。提交说明写的是"my choice, reported to the Supervisor"，没有记录用户或 Supervisor 同意越过 12-06 的规则。这种情形在监狱不难碰到：README 3a 自己写了 26 级 Insurgent 会抢 24 级 Prisoner 的锁定，而拉怪开头治疗的仇恨常常让怪先冲治疗（likely：日志里没有拉怪时怪的目标记录）。

修法：`prepare` 每轮先调 `S.fleeing(c)`（`tank.py:557`），它在 `memory["flee"]["track"]` 里给每只看得见的怪留 `FLEE_TRACK_S` 2.5 秒的位置（`decide/trees/shared.py:442`）。6 码外的候选再要求它没在靠近坦克：

```python
def closing(c, y):
    """y got COMING_MIN_YD closer to the tank over COMING_WINDOW_S (the flee track kept every pass)."""
    pts = [(t, p) for t, p in ((c.memory.get("flee") or {}).get("track") or {}).get(y["id"], [])
           if c.now - t <= COMING_WINDOW_S]
    me = c.my["pos"]
    return len(pts) > 1 and dist(pts[0][1][:2], me[:2]) - dist(pts[-1][1][:2], me[:2]) >= COMING_MIN_YD

# outranking:
    and (dist(y["pos"], me) <= TAUNT_REACH_YD or (walk_clear(c, y) and not closing(c, y)))
```

在临时副本里套上这段，场景变成表里"建议的修法"那一行，test_tank 112 条全过。B 跑过来的这几轮 A 仍是锁定，B 不是 focus，法师照常解救治疗；B 停在治疗身上、离坦克 10 码不再靠近时，G1 照样接过并马上走过去。这一轮才第一次出现的怪只有一个轨迹点，会被当作没在靠近；实际拉怪时，怪在进入 15 码之前就已经出现在 look 里。如果用户希望跑过来的也迎上去，就要作为越过 12-06 规则的问题单独问他。

### `outrank` 标记的寿命

标记在 `outrank()` 里打上（`tank.py:509`），只在 `memory["lock"]` 被换掉（`take_lock`、`take_near`）或结束（`end_lock`）时消失，所以规则 1 新选的锁定、`near_mob` 换上的锁定都不带它。第一次 attack 受理后锁定是 `on_lock`，不再查远处目标表。标记只在 `attacking` 没设上或被清掉时才重新起作用：attack 被拒，或撤退的 `r_stop_attack`（`shared.py:661-667`）。这时 `outranked_far`（`:892-897`）只看标记和 `walk_clear`：

```
副本，G1 换到 10 码外的 B，attack 被拒；下一轮 B 在 25 码外打满血的骑士
  b31342d：    far_lock/outranked attack B
  去掉标记：   in_instance, in_instance, instance_on_member attack B
副本，G1 换到 4 码内的 B 并打上；撤退两轮（stop_attack、walk）；撤退结束时 B 在 20 码外打满血的骑士
  b31342d：    far_lock/outranked attack B
  去掉标记：   in_instance, in_instance, instance_on_member attack B
```

两种情况下 B 都已经不符合 G1：受害者满血，离坦克超出 `OUTRANK_YD`。差别不只是早 2 秒。撤退结束时还在战斗里，追着队伍的怪多半正在靠近（likely），`in_instance` 会等它们过来，带标记的锁定却让坦克马上朝它们走回去。锁定没有目标时，`idle_hostiles`（`tank.py:362`）把它自己算作闲怪，`walk_clear` 不成立，这一行碰巧不走；这是副作用，不是设计。修法：`outranked_far` 加上 `endangered(c, victim(lock(c)))` 和 `c.flags["yd"] <= OUTRANK_YD`；在临时副本里套上后，两个场景都回到 `in_instance` → G2，test_tank 全过。另外在 `learn()` 里，attack 在锁定上受理后清掉标记。

### 6–15 码换锁之后

`Sim` 大陆场景，B 在 12 码外打治疗：换锁那一轮 attack，坦克到 6 码那一轮放仇恨技能（Taunt 要 4.5 码内），到 3 码那一轮 Taunt，换锁时查过的 `taunt_ready` 撑得到那时。旧锁定 A 打的是坦克时会跟过来。坦克走开十几码后，8–10 码的群体仇恨技能够不着 A，A 比 6 码版本更容易转去打治疗；转过去以后 A 不是 focus，法师会解救。这是放宽到 15 码本身的代价，不单列问题。

几只候选同时成立时，`outranking` 按品级、等级、距离排序（`tank.py:492`）。6 码时候选都在近战距离内，排序不影响走位；15 码时它决定坦克往哪里走。场景：锁定 A（精英 25）在 2 码；C（精英 27）在 3 码打治疗；B（精英 29）在 14 码外打血量 40% 的法师。结果是锁定 B，`far_lock/outranked` attack B，A 以 `outranked` 结束。坦克离开正在打治疗的 C，而 C 比 B 低，之后也抢不回锁定。G1 对治疗是"不论血量"都保护，排序却不看谁在被打。在临时副本里把排序改成先放 6 码内的候选，test_tank 全过。

换锁当轮，`prepare` 和 `outranked` 行用同一份数据算 `walk_clear`，所以当轮总会发出 attack。这次 attack 被拒（或被同一轮更前面的 `stop_chase` 占掉）、下一轮 B 附近又出现闲怪时，坦克就停在 `in_instance`：

```
副本，B 在 10 码外打治疗，attack 被拒；下一轮一只闲怪出现在 B 13 码处，A 转去打治疗
  far_lock/outranked attack B（被拒）
  锁 B far_lock/in_instance，focus = B   ×4
```

`test_the_outranked_row_needs_the_walk_still_clear_and_a_g1_lock`（`test_tank.py:418-434`）把这种停住写成了期望，而这正是提交说明想避免的局面（"leave the mob it fights in melee for one it then only waits for"）。focus 留在 B 上（`tank.py:582`），法师的解救和羊都跳过 focus（`mage.py:1214`）：B 在治疗身上，坦克不去，法师也不管，直到 B 自己过来或闲怪离开。attack 被拒的频率日志里查不到，所以只算 possible。修法：远处的 G1 锁定在 `outranked` 行不再成立、坦克又没打上它时，把锁定交回规则 1（新的结束原因，不算击杀）；或者至少这时不发 focus。

### `walk_clear` 能不能做到"不能招惹更多"

G1 的 6–15 码走位全靠 `walk_clear`（`tank.py:880-889`）：B 15 码内没有闲怪（`idle_near_lock`），坦克到 B 的直线也不会更靠近一只闲怪（`stirs_on_the_way`）。它有三处边界。只查直线：服务器会绕墙走，监狱两侧是牢房，绕过去的那段路查不到（G2 首轮评审第 6 条，文档已注明）。只按字面 15 码：cmangos 的 `Creature::GetAttackDistance` 按同级 20 码、每差一级约 1 码算仇恨半径，闲怪在 B 16–19 码外时检查放行，坦克走到 B 身边就进了它的仇恨半径（likely：按 cmangos 源码的默认公式，这台服务器的 `Rate.Creature.Aggro` 没查）。只看至少一个队员 look 里出现的怪：墙后、视野外的不算。反方向的偏差是安全的：坦克已经站在旁边的闲怪也会挡住 G1，怪多的房间里 6–15 码的 G1 会少触发。

`PICK_IDLE_YD` 规则 1 和 G2 也在用，改它会连带改变选锁和 G2，应当交用户定；可以只给 G1 的走位用更大的半径，例如 20 码。

### 开关打开时

`heal_reach` 打开时，`outranked` 行（`tank.py:948`）排在 `healer_far`（`:959`）前面。大陆场景：治疗在坦克身后 45 码，B 在前方 12 码打血量 40% 的法师，离治疗 57 码，比坦克离治疗还远：

```
b31342d：                     far_lock/outranked attack B（换锁当轮）
attack 被拒、再去掉标记：     coming, coming, healer_far, healer_far, healer_far, healer_far
```

Supervisor 的 30 码规则只豁免 `on_healer`。打治疗的 G1 锁定本来就在治疗身边，豁免与否结果一样；打低血队员的 G1 锁定可能离治疗很远，这条规则和治疗位置读不到时的 10 秒等待对它都不起作用。README 第 11 条第 8 行（`decide/README.md:404`）只写了"副本里第 2、3 条先成立"，没提第 1 行在大陆上也排在它前面。`near_mob_over_far_lock` 只在 `healer_far` 成立时起作用，G1 锁定走得过去时轮不到它。

### 前两轮 G1 评审的遗留项

已解决：首轮第 3 条（Taunt 冷却）和第 7 条（快死的锁定）由 `taunt_ready`、`nearly_dead` 处理，测试在 `test_tank.py:467`、`:460`，`:460` 也有修正轮第 6 条要的恰好 20% 用例。修正轮第 2 条（观察空档就重看）在 main 上随 G2 改成了 `WATCH_GAP_S` 4 秒，README 第 11 条第 2、5、9 行和角色文档对应行都写的是 4 秒。

仍然有效，文档写明"留给用户定"，与代码一致：修正轮第 3 条，锁定逃跑时 20% 闸门照样生效（用户的"锁定 ≤20% 先打死…保持不变"保留了闸门，没有专门回答逃跑的情况）；修正轮第 4 条，演练时不看 Taunt 冷却（`decide/execute.py:361-363` 在 `:371` 打冷却标记之前返回）；首轮第 2 条 / 修正轮第 1 条，最近的锁定被闲怪挡住时另一只走得过去的没人接，`pick_lock` 没改。15 码的 G1 现在能补上最后这条的一部分：比被挡住的锁定更危险、在 15 码内打治疗、走得过去的那只会被接走。首轮第 4–6 条（字面 15 码、只查直线、锁定没有目标就不走）现在也是 G1 走位的边界，见上面两节。

### 文档

README 3a（`decide/README.md:379`）、第 11 条第 1 行（`:397`）、角色文档的锁定结束表（`:48`）、G1 段落（`:53`）、远处目标表第 1 行（`:112`）和常量表（`:157`）与代码一致。提交说明说"prepared on a branch, NOT decided"的措辞已经替换，但角色文档还剩两处：状态图里 `Locked --> Locked : outranked（G1，分支上准备，未定）`（`:36`），以及第 6 节"G1（分支上准备，等用户答复）是第二种的窄版：只在更危险的怪打治疗或低血队员、而且在近战距离内时换"（`:192`），后者既没反映已经上线，也没反映 15 码。

README 3a 写的是"实现者自己定的（用户按评分表上线时说照原来的取值）：50% 这条线；稀有和精英算同一档；6–15 码要走过去时的不惊怪检查和马上过去"，角色文档 `:53` 相同。用户确认的只是前两项；后两项是 b31342d 新加的，用户没有确认，而且"马上过去"越过了 12-06 的副本等待和 v1 的 4 秒等待。分开写，用户才看得出要他决定的是什么。

### 测试

`Outrank` 钉住了：15 码以内接、以外不接（8 / 14.5 码接，16 码不接）；6 码外要 `walk_clear`，大陆和副本都测；4 码内不查闲怪；远处的 G1 锁定当轮 attack，原因文本带换锁说明；标记行要 `walk_clear` 和 G1 锁定；表的顺序。提交说明列的变异没有重跑。另试了三个边界变异：`tank.py:488` 的 `<= OUTRANK_YD` 改成 `<`、`:489` 的 `<= TAUNT_REACH_YD` 改成 `<`、`:463` 的 `< OUTRANK_HP` 改成 `<=`，test_tank 112 条都能过。第 1、2、3 条的修法套上后 test_tank 也都能过，现有测试没有决定这些行为。

Not tested：跑过来的候选（拉怪）；attack 被拒或撤退后标记还在、受害者或距离已经变了；多候选时近处打治疗的和远处等级更高的；`heal_reach` 打开时的 `outranked` 行；换锁走过去之后的嘲讽（`test_a_far_g1_lock_is_walked_to_at_once` 只看第一轮）；恰好 15 码、恰好 6 码附近有闲怪、恰好 50%。

</details>

<details>
<summary>File map</summary>

- `decide/trees/tank.py`（CRLF）：`OUTRANK_*` 常量；`take_lock`（从 `update_lock` 抽出）；`rank_tier` / `level_of` / `outranks` / `endangered` / `nearly_dead` / `taunt_ready` / `outranking` / `outrank` / `outrank_why`；`prepare` 改为 `outrank(c, *update_lock(c))`；`outranked_far`、`go_outranked` 和 `FAR_LOCK` 第一行；模块说明。
- `decide/tests/test_tank.py`（LF）：`Outrank` 类；`FarLock.test_the_table_order` 加 `outranked`。
- `decide/README.md`（CRLF）：第 3 条加 G1 例外和 `outranked` 结束；新 3a；第 11 条远处目标表加第 1 行，重新编号为 1–9。
- `决策树/Owentank-坦克-决策树.md`（LF）：状态图、锁定结束表、G1 段落、远处目标表、常量表、why 文本、和草案的不同。
- `heal-guard-app/renderer/renderer.js`：`NODE.outranked = '换打更危险的怪：上前'`。
- `heal-guard-app/test/check.js`：这个节点名的显示检查（临时副本里通过；另外 3 条失败是因为副本里没有真实日志）。

验证：工作区根目录下 `python -m unittest discover -s decide/tests -t .`，893 条 OK。场景、变异和修法探针都在 `%TEMP%\2\g1-review-scratch`（`git archive b31342d` 解出）里跑，没有改工作区，没有连游戏服务器。完整差异：`git diff ccd147c b31342d`。

</details>

Verdict: NEEDS_CHANGES
