"""Compare each character's skill file (decide/skills/<Name>.json) with its spellbook; after a level-up, add the
skills learned since (user 2026-12-04: "角色升级后，会增加新技能").

  python -m decide.skills_sync                  # report only, every member (run from the project root)
  python -m decide.skills_sync --write          # also add the new skills to the files
  python -m decide.skills_sync --who Owenfrost  # one member

Per member: learned but not in the file (with --write added as {"use": "unconfigured", "enabled": true}: fill in
use / target / tables by hand afterwards); in the file but not learned yet (used as soon as it is learned); a
learned rank without its own row in a rank table (the lower rank's value is used until you add it).
Existing entries are never changed; before writing, the old file is kept as <Name>.json.bak; a missing file is
created with every learned skill. Reads the game only through `spellbook`, one call per member.
The guards read their file at start: restart them after editing a file."""
import argparse
import os
import sys
from datetime import date

from collector import config as collector_config
from collector import mcp
from . import skills

CLASS_OF = {"Owentank": "warrior", "Owenlight": "paladin", "Owenheal": "priest", "Owenfrost": "mage", "Owenblade": "rogue"}


def sync_one(name, role, book, base=None, write=False, today=None):
    """One member: compare its file with `book` (spellbook entries) and, with write, add the new skills.
    -> {"name", "file", "created", "added", "not_learned", "unconfigured", "rank_missing", "error"}."""
    today = today or date.today().isoformat()
    p = skills.path_for(name, base)
    cfg, err = skills.load(name, base)
    created = False
    if err and not err.startswith("missing"):
        return {"name": name, "file": str(p), "error": err}
    if err:
        cfg, created = {"character": name, "class": role, "updated": today, "skills": {}}, True
    cmp = skills.compare(cfg, book)
    added = []
    if write and (cmp["unconfigured"] or created):
        added = skills.add_learned(cfg, book, today)
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists():
            p.with_suffix(".json.bak").write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(skills.dump(cfg), encoding="utf-8")
        os.replace(tmp, p)
    return {"name": name, "file": str(p), "created": created and write, "added": added, **cmp, "error": None}


def report(r):
    lines = [f"## {r['name']}  ({r['file']})"]
    if r.get("error"):
        return "\n".join(lines + [f"  错误：{r['error']}"])
    if r.get("created"):
        lines.append("  新建了技能文件")
    lines.append(f"  学会了、文件里没有：{'、'.join(r['unconfigured']) or '无'}")
    if r.get("added"):
        lines.append(f"  已加进文件（use=unconfigured，请补上用途和数值）：{'、'.join(r['added'])}")
    lines.append(f"  文件里有、还没学会：{'、'.join(r['not_learned']) or '无'}")
    lines.append(f"  等级表缺这一级（暂用低一级的值）：{'、'.join(r['rank_missing']) or '无'}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m decide.skills_sync", description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true", help="add the newly learned skills to the files")
    ap.add_argument("--who", action="append", help="member name; repeatable (default: every member)")
    a = ap.parse_args(argv)
    cfg = collector_config.load()
    want = {w.lower() for w in a.who or []}
    out = []
    for name, m in cfg["members"].items():
        if want and name.lower() not in want:
            continue
        try:
            book = mcp.Client(m["server"], cfg["mcp_config"]).call("spellbook")
        except Exception as e:  # noqa: BLE001
            out.append({"name": name, "file": str(skills.path_for(name)), "error": f"spellbook: {type(e).__name__}: {e}"})
            continue
        if not isinstance(book, dict) or not book.get("spells"):
            out.append({"name": name, "file": str(skills.path_for(name)), "error": f"spellbook: {str(book)[:160]}"})
            continue
        out.append(sync_one(name, CLASS_OF.get(name, ""), book["spells"], write=a.write))
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    print("\n\n".join(report(r) for r in out))
    if not a.write and any(r.get("unconfigured") for r in out):
        print("\n加 --write 把新技能加进文件；改完文件后重启这个角色的决策进程才生效。")
    return 1 if any(r.get("error") for r in out) else 0


if __name__ == "__main__":
    sys.exit(main())
