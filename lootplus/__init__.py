"""loot+ (docs/design-loot-plus-20261209.md): post-fight looting, bag clearing and master-loot gear. The pure functions
(plan, bags, gear, items, config), the runner (runner.Looter, hosted by the long move's service: longmove/__main__.py)
and its HTTP handlers (http.py, forwarded by longmove/http.py). lootplus/config.json's mode is off by default."""
