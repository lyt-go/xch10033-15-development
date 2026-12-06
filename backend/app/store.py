"""Durable module records; a write transaction holds its snapshot through validation."""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3

from app.seed import SEED_ROWS

# 封堵联/凭据属于监测井的办理过程记录，不单独计入18个业务模块的对外统计。
AUXILIARY_MODULES = {"seal_batch", "seal_credential"}


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.active = ContextVar("workbench_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def edit(self, module):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = self.read(db, module)
            token = self.active.set((db, module, records))
            try:
                yield
                db.execute(
                    "UPDATE modules SET records=? WHERE name=?",
                    (json.dumps(records, ensure_ascii=False), module),
                )
            finally:
                self.active.reset(token)

    def read(self, db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def write(self, module, records):
        """按模块整表落盘；多模块联办时由调用方持有一个事务连接顺序提交。"""
        with closing(self.connect()) as db, db:
            db.execute(
                "UPDATE modules SET records=? WHERE name=?",
                (json.dumps(records, ensure_ascii=False), module),
            )

    def delete(self, module, entry_id):
        """从当前事务快照中移除一条记录（清理未落盘的临时凭据时使用）。"""
        active = self.active.get()
        if not active:
            return
        _, _, records = active
        if isinstance(records, dict):
            rows = records.setdefault(module, self.read(active[0], module))
        else:
            rows = records
        rows[:] = [row for row in rows if row.get("id") != entry_id]

    def module_names(self):
        return sorted(name for name in SEED_ROWS if name not in AUXILIARY_MODULES)

    def rows(self, module):
        active = self.active.get()
        if active:
            db, current, records = active
            if isinstance(records, dict):
                return records.setdefault(module, self.read(db, module))
            return records if module == current else self.read(db, module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    @contextmanager
    def transaction(self):
        """跨模块办理事务：同一连接内读到各模块最新快照，退出时统一落盘。

        可重入：已经在事务里（外层 transaction 或单模块 edit）时直接复用当前快照，
        由最外层统一落盘，避免在同一连接上重复 BEGIN 造成自锁。
        """
        outer = self.active.get()
        if outer is not None:
            _, _, records = outer
            yield records if isinstance(records, dict) else None
            return

        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = {
                name: self.read(db, name)
                for name in SEED_ROWS
            }
            token = self.active.set((db, None, records))
            try:
                yield records
                for name, rows in records.items():
                    db.execute(
                        "UPDATE modules SET records=? WHERE name=?",
                        (json.dumps(rows, ensure_ascii=False), name),
                    )
            finally:
                self.active.reset(token)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                if key in AUXILIARY_MODULES:
                    continue
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}


store = Store()
