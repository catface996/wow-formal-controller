# 五人队任务宪法

用户指定的严格优先级：全队安全 > 任务一次完成率 > 效率。低位目标不得抵消高位约束。

1. 安全：逐人确认存活、集结、脱战或可控接敌、治疗可及及撤退线。复活虚弱不进危险区。同级或更高的怪逐个清理，不能隔离就不拉；人员掉队、意外引怪或视野丢失时停止推进，先保人。空攻击者列表不证明安全。
2. 一次完成率：安全条件满足后再规划目标、物资与路线。五人共有任务须逐人核对；在任何角色交付前，必须有同一轮新鲜 quest_log 证据显示五人该任务均为 status=complete 且全部 objectives done。只要一人 incomplete、缺任务或状态未知，就禁止对任何人交付，继续补齐或停止。历史上已提前领奖无法回滚，须作为例外记录；仅在其余仍持有任务的角色全部 complete 后才可交付剩余角色，不把 rewarded 当作本次 5/5 Complete。交付后逐人核实奖励。
3. 效率：仅在前两条同等满足时比较经验、耗时与顺路收益；不为省时冒险。

## 移动规则（2026-12-03 加入，本体 OperatingRule 2128463500316508162 / Route 2128463528061829121）

- **跨区一律先飞，绝不长徒步**：已发现飞行点 Ironforge(6) ↔ Stormwind(2) ↔ Sentinel Hill(4) ↔ Lakeshire(5) ↔ Darkshire(12)，Thelsamar(8) ↔ Ironforge(6)；Ironforge↔Stormwind 另有 Deeprun Tram。
- 区内移动 ≤150 码可徒步；跨区段不应出现 >200 码连续徒步。
- **炉石是唯一传送**（60 分钟 CD）：到达常驻任务区后立刻 `set_home` 重绑。Redridge 的常驻点绑 **Lakeshire 旅店**。
- 飞行管理员坐标：Thelsamar=Thorgrum Borrelson（镇北）；Ironforge=Gryth Thurden(-4821,-1152,502)；Stormwind=Dungar Longdrink(-8839,487.5,78.2)；Sentinel Hill=Thor(-10628,1037,34)。
- 坑：Stormwind 落地平台 z≈109，Dungar 在 z≈78，必须**小步（每次 4–6 码）下坡**，直接 path_plan 会 partial；Thelsamar 飞行管理员不在镇中心。
