"""数据库：本机状态库、业务记录库、跨进程操作锁与按内容寻址的证据存储。

两组表：
- 本机状态始终在项目数据目录的 board.sqlite3：检出、运行与编写工作的本机部分、启动、环境、浏览器、租约、身份计数、配方留痕、服务停启。
- 业务记录在业务记录库：config.yaml 写了 shared_database 时是共享的 PostgreSQL，否则是同一个 board.sqlite3。
  两种库同一套表与 SQL（占位符写 ?，取新行编号用 RETURNING，去重用 ON CONFLICT），只有连接、事务和加锁按库分开写。
  结果、标注（以及运行记录）共用 counters 表里的一串递增序号，状态推导只比较序号。
证据文件不在数据库里：按 sha256 存放在数据根目录（项目数据目录的上一级）的 evidence/，不随项目数据目录重建而丢失。
"""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shlex
import sqlite3
import threading
import time
import uuid

from .errors import APIError

VERSION = 18         # 业务记录表（共享库与本机库里的业务记录）的格式
LOCAL_VERSION = 8    # 本机状态库（board.sqlite3 的 user_version）的格式，与业务记录的格式分开
LOCAL_PRODUCT = 'local'
RECORDS_LOCK = 7210021

# 格式 7 建处置表时的写法（按 文件 + 场景 + 分支）；格式 12 起处置只认场景编号，见 DISPOSITIONS_DDL。
DISPOSITIONS_DDL_7 = """
CREATE TABLE dispositions(
  product TEXT NOT NULL REFERENCES products(id),
  file TEXT NOT NULL,
  scenario TEXT NOT NULL,
  branch TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('human', 'shelved')),
  reason TEXT NOT NULL,
  "by" TEXT NOT NULL,
  at TEXT NOT NULL,
  PRIMARY KEY (product, file, scenario, branch))
"""

DISPOSITIONS_DDL = """
CREATE TABLE dispositions(
  product TEXT NOT NULL REFERENCES products(id),
  scenario TEXT NOT NULL,
  branch TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('human', 'shelved')),
  reason TEXT NOT NULL,
  "by" TEXT NOT NULL,
  at TEXT NOT NULL,
  PRIMARY KEY (product, scenario, branch))
"""

# 上线登记：一次上线一行；release_scenes 是当时每条可执行场景的那一版（内容、状态、所取的结论、上线分支上的处置），
# release_rules 是当时每条 SOP 规则的原文。seq 与结果、标注共用一串序号，用来判断某条结果在上线之前还是之后。
RELEASES_DDL = ("""
CREATE TABLE releases(
  id {id},
  product TEXT NOT NULL REFERENCES products(id),
  seq BIGINT NOT NULL,
  name TEXT NOT NULL,
  branch TEXT,
  note TEXT,
  human_accepted INTEGER NOT NULL DEFAULT 0,
  machine TEXT NOT NULL,
  checkout TEXT NOT NULL,
  "by" TEXT NOT NULL,
  at TEXT NOT NULL,
  UNIQUE(product, name))
""", """
CREATE TABLE release_scenes(
  release BIGINT NOT NULL REFERENCES releases(id),
  scenario TEXT NOT NULL,
  fingerprint TEXT NOT NULL,
  file TEXT NOT NULL,
  node TEXT NOT NULL,
  title TEXT NOT NULL,
  content TEXT NOT NULL,
  state TEXT NOT NULL,
  result BIGINT,
  disposition TEXT,
  PRIMARY KEY(release, scenario))
""", """
CREATE TABLE release_rules(
  release BIGINT NOT NULL REFERENCES releases(id),
  sop TEXT NOT NULL,
  rule TEXT NOT NULL,
  title TEXT NOT NULL,
  digest TEXT NOT NULL,
  text TEXT NOT NULL,
  PRIMARY KEY(release, sop, rule))
""")

# 各检出进行中的改动（相对已上线内容改过或新增的规则与场景，连内容），每个检出一组，随检出的内容同步。
INFLIGHT_DDL = """
CREATE TABLE inflight(
  product TEXT NOT NULL REFERENCES products(id),
  machine TEXT NOT NULL,
  checkout TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('rule', 'scenario')),
  target TEXT NOT NULL,
  branch TEXT,
  digest TEXT NOT NULL,
  base TEXT,
  title TEXT NOT NULL,
  content TEXT NOT NULL,
  refs TEXT NOT NULL DEFAULT '[]',
  file TEXT,
  "by" TEXT,
  at TEXT NOT NULL,
  PRIMARY KEY (product, machine, checkout, kind, target))
"""

# 每一版内容第一次登记时在哪个分支上，之后不改也不删：检出换分支、移除或在别的机器上再检出，都不影响这一版是谁先写出来的。
INFLIGHT_ORIGINS_DDL = """
CREATE TABLE inflight_origins(
  product TEXT NOT NULL REFERENCES products(id),
  kind TEXT NOT NULL CHECK (kind IN ('rule', 'scenario')),
  target TEXT NOT NULL,
  digest TEXT NOT NULL,
  branch TEXT NOT NULL,
  at TEXT NOT NULL,
  PRIMARY KEY (product, kind, target, digest))
"""

# 口径存疑：对一条规则（rule 为规则引用）或还没有规则覆盖的业务点（rule 为空）提出的疑问。
# 由人决定（decision、decided_by），决定写回业务 SOP 后关闭（closed_*）；digest 是提出时这条规则线上原文的摘要。
DOUBTS_DDL = """
CREATE TABLE doubts(
  id {id},
  product TEXT NOT NULL REFERENCES products(id),
  rule TEXT,
  title TEXT NOT NULL,
  text TEXT NOT NULL,
  digest TEXT,
  raised_by TEXT NOT NULL,
  raised_via TEXT NOT NULL CHECK (raised_via IN ('board', 'mcp', 'cli')),
  machine TEXT,
  raised_at TEXT NOT NULL,
  decision TEXT,
  decided_by TEXT,
  decided_at TEXT,
  earlier TEXT,
  closed_by TEXT,
  closed_at TEXT,
  closed_note TEXT)
"""

# 业务 SOP 引用的 Notion 页面各版的文字（清理过的，见 notion.clean）：Notion 的接口不给历史，取到新的一版就存一行，编号大的较新。
# version 是文字的摘要；fetched_at 是第一次取到这一版的时间，seen_at 是最近一次取到、仍是这一版的时间；missing 是有几处没有读到。
NOTION_PAGES_DDL = ("""
CREATE TABLE notion_pages(
  id {id},
  product TEXT NOT NULL REFERENCES products(id),
  page TEXT NOT NULL,
  version TEXT NOT NULL,
  title TEXT NOT NULL,
  text TEXT NOT NULL,
  missing INTEGER NOT NULL DEFAULT 0,
  edited_at TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  seen_at TEXT NOT NULL)
""", 'CREATE INDEX notion_pages_page ON notion_pages(product, page)')

NOTES_DDL = """
CREATE TABLE notes(
  id {id},
  product TEXT NOT NULL REFERENCES products(id),
  scope TEXT NOT NULL CHECK (scope IN ('product', 'entry', 'file')),
  target TEXT NOT NULL DEFAULT '',
  text TEXT NOT NULL,
  machine TEXT,
  run BIGINT,
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  confirmed_by TEXT,
  confirmed_at TEXT,
  disputes TEXT NOT NULL DEFAULT '[]',
  removed_by TEXT,
  removed_at TEXT)
"""

DEFINITIONS_DDL = """
CREATE TABLE {table}(
  product TEXT NOT NULL REFERENCES products(id),
  kind TEXT NOT NULL CHECK (kind IN ({kinds})),
  name TEXT NOT NULL,
  body TEXT NOT NULL,
  machine TEXT,
  updated_by TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (product, kind, name))
"""
DEFINITION_KINDS_10 = "'entry', 'service', 'recipe'"
DEFINITION_KINDS = "'entry', 'service', 'recipe', 'environment'"

# 运行摘要（work.result 与本机 local_work.result）里不再使用的字段：格式 11 升级从业务摘要与本机摘要里去掉。
OBSOLETE_SUMMARY_FIELDS = ('product_changed', 'allowed_open_fix')


def rename_rebuilt_constraints(db):
    """PostgreSQL 按建表时的表名（definitions_11）给重建的产品定义表起约束名；改回新建库的名字，之后的升级按名称找得到。
    SQLite 的约束没有名字，不用改。"""
    if db.dialect != 'postgres':
        return
    for row in db.all("SELECT conname FROM pg_constraint WHERE conrelid = 'definitions'::regclass"):
        name = row['conname']
        if name.startswith('definitions_11_'):
            db.execute(f'ALTER TABLE definitions RENAME CONSTRAINT "{name}" TO "definitions_{name[len("definitions_11_"):]}"')


def drop_obsolete_summary_fields(db):
    """格式 11 升级的最后一步：逐条去掉运行业务摘要里不再使用的字段，其余原样写回。"""
    rows = db.execute("SELECT id, result FROM work WHERE result IS NOT NULL").fetchall()
    for row in rows:
        summary = loads(row['result'])
        if isinstance(summary, dict) and any(field in summary for field in OBSOLETE_SUMMARY_FIELDS):
            for field in OBSOLETE_SUMMARY_FIELDS:
                summary.pop(field, None)
            db.execute('UPDATE work SET result=? WHERE id=?', (dumps(summary), row['id']))


def scope_files(values):
    """运行、沉淀与启动的范围里旧场景键（<文件>#<编号>）的文件部分。范围是 [{scenario: 键, …}] 或 [键, …]，
    每一项都在写场景键的位置上，所以这里不用再对照已知的文件名。"""
    names = set()
    for raw in values:
        items = loads(raw, []) if raw else []
        for item in items if isinstance(items, list) else []:
            key = item.get('scenario') if isinstance(item, dict) else item
            if isinstance(key, str) and key.count('#') == 1 and not key.startswith('#') and not key.endswith('#'):
                names.add(key.partition('#')[0])
    return names


def scenario_files(db):
    """业务记录里出现过的场景文件名：旧场景键（<文件>#<编号>）的文件部分只认这些。
    取自结果与批注登记的文件名，以及运行范围里的场景键（没有结果的场景也在范围里出现过）。"""
    names = {row[0] for row in db.all('SELECT DISTINCT file FROM results')}
    names |= {row[0] for row in db.all('SELECT DISTINCT file FROM annotations')}
    return names | scope_files(row['scope'] for row in db.all("SELECT scope FROM work WHERE kind IN ('run', 'distill')"))


def bare_keys(value, files):
    """把记录里的旧场景键 <文件>#<编号> 改成编号：只改整个值就是场景键的文字（文件部分是已知的场景文件，
    编号部分不含 # 与空白），说明、发现这些带 # 的整段文字原样保留。"""
    if isinstance(value, str):
        head, separator, tail = value.partition('#')
        return tail if separator and tail and '#' not in tail and not any(c.isspace() for c in tail) and head in files else value
    if isinstance(value, list):
        return [bare_keys(item, files) for item in value]
    if isinstance(value, dict):
        return {bare_keys(key, files): bare_keys(item, files) for key, item in value.items()}
    return value


def rewrite_json_keys(db, table, columns, files, *, key='id'):
    for row in db.all(f'SELECT {key}, {", ".join(columns)} FROM {table}'):
        for column in columns:
            if row[column] is None:
                continue
            value = loads(row[column])
            changed = bare_keys(value, files)
            if changed != value:
                db.execute(f'UPDATE {table} SET {column}=? WHERE {key}=?', (dumps(changed), row[key]))


def scenarios_by_number(db):
    """格式 12：场景只认编号。处置去掉文件名（同一场景在两份文件里各有一条时留较新的处置），
    结果改按 场景 + 指纹 查找（保留登记时所在的文件名，只用于显示），运行摘要与待人处理里的旧场景键改成编号。"""
    files = scenario_files(db) | {row[0] for row in db.all('SELECT DISTINCT file FROM dispositions')} \
        | {row[0] for row in db.all('SELECT DISTINCT file FROM draft_approvals')}
    rows = db.all('SELECT product, scenario, branch, kind, reason, "by", at FROM dispositions ORDER BY at')
    db.execute('DROP TABLE dispositions')
    db.execute(DISPOSITIONS_DDL)
    for row in rows:
        db.execute('INSERT INTO dispositions(product, scenario, branch, kind, reason, "by", at) VALUES (?,?,?,?,?,?,?) '
                   'ON CONFLICT(product, scenario, branch) DO UPDATE SET kind=excluded.kind, reason=excluded.reason, '
                   '"by"=excluded."by", at=excluded.at', tuple(row[name] for name in ('product', 'scenario', 'branch', 'kind', 'reason', 'by', 'at')))
    db.execute('DROP INDEX results_lookup')
    db.execute('CREATE INDEX results_lookup ON results(product, scenario, fingerprint)')
    rewrite_json_keys(db, 'work', ('scope', 'result', 'services'), files)
    rewrite_json_keys(db, 'attention', ('scenarios', 'hold'), files)


RULE_CHECKS_DDL = ('''
CREATE TABLE rule_checks(
  id {id},
  product TEXT NOT NULL REFERENCES products(id),
  rule TEXT NOT NULL,
  digest TEXT NOT NULL,
  work BIGINT NOT NULL REFERENCES work(id),
  launch BIGINT,
  session TEXT,
  machine TEXT NOT NULL,
  branch TEXT,
  checked_by TEXT NOT NULL,
  result TEXT NOT NULL,
  checked_at TEXT NOT NULL)
''', 'CREATE INDEX rule_checks_lookup ON rule_checks(product, rule, digest)')


GUIDE_DDL = ('''
CREATE TABLE guides(
  id {id},
  product TEXT NOT NULL REFERENCES products(id),
  sop TEXT NOT NULL,
  body TEXT NOT NULL,
  scenes TEXT NOT NULL,
  work BIGINT NOT NULL REFERENCES work(id),
  branch TEXT,
  published_by TEXT NOT NULL,
  published_at TEXT NOT NULL)
''', 'CREATE INDEX guides_lookup ON guides(product, sop)', '''
CREATE TABLE guide_checks(
  id {id},
  product TEXT NOT NULL REFERENCES products(id),
  sop TEXT NOT NULL,
  digest TEXT NOT NULL,
  work BIGINT NOT NULL REFERENCES work(id),
  launch BIGINT,
  session TEXT,
  machine TEXT NOT NULL,
  branch TEXT,
  checked_by TEXT NOT NULL,
  checked_at TEXT NOT NULL)
''', 'CREATE INDEX guide_checks_lookup ON guide_checks(product, digest)')


CHOICES_17 = ("""
CREATE TABLE choices(
  id {id},
  product TEXT NOT NULL REFERENCES products(id),
  machine TEXT NOT NULL, checkout TEXT NOT NULL, branch TEXT NOT NULL,
  sop TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('visible','irreversible','minor')),
  late INTEGER NOT NULL CHECK(late IN (0,1)),
  title TEXT NOT NULL, situation TEXT NOT NULL, options TEXT NOT NULL, reason TEXT NOT NULL,
  created_by TEXT NOT NULL, created_at TEXT NOT NULL,
  answer TEXT, answered_by TEXT, answered_via TEXT CHECK(answered_via IN ('board','session')),
  answered_at TEXT, earlier TEXT NOT NULL DEFAULT '[]', closed_at TEXT, closed_note TEXT)
""", 'CREATE UNIQUE INDEX choices_active ON choices(product,branch,sop,title) WHERE closed_at IS NULL')


CHOICES_DDL = ("""
CREATE TABLE choices(
  id {id},
  product TEXT NOT NULL REFERENCES products(id),
  machine TEXT NOT NULL, checkout TEXT NOT NULL, branch TEXT NOT NULL,
  sop TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('ask','tell','irreversible')),
  line TEXT, quotes TEXT NOT NULL DEFAULT '[]', told_at TEXT, seen_at TEXT, seen_by TEXT,
  title TEXT NOT NULL, situation TEXT NOT NULL, options TEXT NOT NULL, reason TEXT NOT NULL,
  created_by TEXT NOT NULL, created_at TEXT NOT NULL,
  answer TEXT, answered_by TEXT, answered_via TEXT CHECK(answered_via IN ('board','session')),
  answered_at TEXT, earlier TEXT NOT NULL DEFAULT '[]', closed_at TEXT, closed_note TEXT)
""", 'CREATE UNIQUE INDEX choices_active ON choices(product,branch,sop,title) WHERE closed_at IS NULL')


SOURCE_CHECKS_DDL = ("""
CREATE TABLE source_checks(
  id {id},
  product TEXT NOT NULL REFERENCES products(id),
  rule TEXT NOT NULL, sentences TEXT NOT NULL,
  work BIGINT NOT NULL REFERENCES work(id),
  launch BIGINT, session TEXT, machine TEXT NOT NULL, branch TEXT,
  checked_by TEXT NOT NULL, result TEXT NOT NULL, checked_at TEXT NOT NULL)
""", 'CREATE INDEX source_checks_lookup ON source_checks(product,rule)')


def rebuild_choices(db):
    db.execute('ALTER TABLE choices RENAME TO choices_17')
    db.execute(CHOICES_DDL[0].replace('{id}', ID_COLUMN[db.dialect]))
    for row in db.all('SELECT * FROM choices_17 ORDER BY id'):
        kind = 'irreversible' if row['kind'] == 'irreversible' else 'ask' if row['kind'] == 'visible' and not row['late'] else 'tell'
        line = row['title'] + ' → ' + json.loads(row['options'])[0]['text'] if kind == 'tell' else None
        values = dict(row, kind=kind, line=line, seen_at=row['answered_at'], seen_by=row['answered_by'], told_at=row['answered_at'])
        del values['late']
        db.execute(f"INSERT INTO choices({','.join(values)}) VALUES ({','.join('?' for _ in values)})", tuple(values.values()))
    db.execute('DROP TABLE choices_17')
    db.execute(CHOICES_DDL[1])
    if db.dialect == 'postgres':
        db.execute("SELECT setval(pg_get_serial_sequence('choices','id'), COALESCE(MAX(id),0)+1, false) FROM choices")


UPGRADES = {
    7: ('创建处置表并更新业务记录格式', (DISPOSITIONS_DDL_7,)),
    8: ('增加原因类别、疑似缺陷与待人处理字段', (
        'ALTER TABLE results ADD COLUMN cause TEXT',
        'ALTER TABLE results ADD COLUMN suspect_defect INTEGER NOT NULL DEFAULT 0',
        'ALTER TABLE attention ADD COLUMN hold TEXT',
    )),
    9: ('创建产品备注与产品定义表，结果增加保留意见与前置缺口', (
        NOTES_DDL,
        DEFINITIONS_DDL.format(table='definitions', kinds=DEFINITION_KINDS_10),
        'ALTER TABLE results ADD COLUMN reservation TEXT',
        'ALTER TABLE results ADD COLUMN gap TEXT',
    )),
    # 格式 11 只在这一处定义：结论只记事实，修复交给项目自己的流程，守护只记索引；结果与运行记下环境（已定决策 33）。
    # 决策 33 之前只有 adapter 拉起的本机环境，已有的 Agent 结果与运行记为“本机”；复核了 Agent 结果的人工标注随所复核的结果
    # （与现行“标注缺省取所复核结果的环境”同一条规则），没有关联结果的人工标注不记环境。
    # SQLite 不能改 CHECK 约束，产品定义表用两种库都能执行的同一组语句重建，另可记环境。
    10: ('删除修复、守护运行、漏检与沉淀登记以及结果与运行上的快照列；结果与运行记下环境，已有的 Agent 结果与运行记为“本机”', (
        'DROP TABLE guard_misses',
        'DROP TABLE guard_runs',
        'DROP TABLE distillations',
        'DROP TABLE fixes',
        'ALTER TABLE results DROP COLUMN product_digest',
        'ALTER TABLE results DROP COLUMN product_changed',
        'ALTER TABLE work DROP COLUMN snapshot',
        'ALTER TABLE work DROP COLUMN product_digest',
        'ALTER TABLE work DROP COLUMN fix',
        'ALTER TABLE results ADD COLUMN environment TEXT',
        'ALTER TABLE work ADD COLUMN environment TEXT',
        "UPDATE results SET environment = '本机' WHERE kind = 'agent'",
        "UPDATE work SET environment = '本机' WHERE kind = 'run'",
        "UPDATE results SET environment = (SELECT reviewed.environment FROM results reviewed WHERE reviewed.id = results.of_result) "
        "WHERE kind = 'manual' AND of_result IS NOT NULL",
        DEFINITIONS_DDL.format(table='definitions_11', kinds=DEFINITION_KINDS),
        'INSERT INTO definitions_11(product, kind, name, body, machine, updated_by, updated_at) '
        'SELECT product, kind, name, body, machine, updated_by, updated_at FROM definitions',
        'DROP TABLE definitions',
        'ALTER TABLE definitions_11 RENAME TO definitions',
        rename_rebuilt_constraints,
        drop_obsolete_summary_fields,
    )),
    # 格式 12 只在这一处定义（已定决策 35）：场景只认编号；新增上线登记与各检出进行中的改动。
    11: ('场景只认编号：处置去掉文件名，记录里的场景键改成编号；创建上线登记与进行中改动的表', (
        scenarios_by_number,
        *RELEASES_DDL,
        'CREATE INDEX release_scenes_lookup ON release_scenes(scenario, fingerprint)',
        INFLIGHT_DDL,
    )),
    # 格式 13 只在这一处定义：口径存疑（对线上口径的疑问由人决定，决定写回业务 SOP 后关闭）。
    12: ('创建口径存疑表', (DOUBTS_DDL,)),
    # 格式 14 只在这一处定义：业务 SOP 引用的 Notion 页面，取到过的各版文字。
    13: ('创建 Notion 页面各版文字的表', NOTION_PAGES_DDL),
    14: ('创建规则核对记录', (*RULE_CHECKS_DDL, 'ALTER TABLE annotations ADD COLUMN gap TEXT', 'DROP TABLE draft_approvals')),
    15: ('保存说明与逐行核对记录', GUIDE_DDL),
    16: ('登记要定的事，删除场景同意记录和旧提问', (*CHOICES_17, 'DROP TABLE IF EXISTS approvals', 'DROP TABLE questions')),
    17: ('逐件告知，拿资料核对规则，记下每一版内容先由哪个分支写出', (
        rebuild_choices,
        *SOURCE_CHECKS_DDL,
        INFLIGHT_ORIGINS_DDL,
        'INSERT INTO inflight_origins(product,kind,target,digest,branch,at) SELECT product,kind,target,digest,branch,at FROM inflight i '
        'WHERE branch IS NOT NULL AND NOT EXISTS (SELECT 1 FROM inflight e WHERE e.product=i.product AND e.kind=i.kind AND e.target=i.target '
        'AND e.digest=i.digest AND e.branch IS NOT NULL AND (e.at,e.machine,e.checkout)<(i.at,i.machine,i.checkout))',
    )),
}

LOCAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS checkouts(
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  slot INTEGER NOT NULL UNIQUE,
  kind TEXT NOT NULL CHECK(kind IN ('main','worktree')),
  paths TEXT NOT NULL,
  env TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  removed_at TEXT);

CREATE TABLE IF NOT EXISTS local_work(
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL CHECK(kind IN ('run','distill','merge','author','draft','atlas')),
  checkout INTEGER NOT NULL REFERENCES checkouts(id),
  status TEXT NOT NULL CHECK(status IN ('prepared','submitted','abandoned')),
  session TEXT,
  operator TEXT NOT NULL,
  implementer TEXT,
  launch INTEGER,
  dir TEXT NOT NULL,
  scope TEXT NOT NULL DEFAULT '[]',
  branch TEXT,
  result TEXT,
  record INTEGER,
  created_at TEXT NOT NULL,
  ended_at TEXT);
-- 同一检出可以有多个 prepared 的运行（按身份分开）；沉淀仍只能有一个。
CREATE UNIQUE INDEX IF NOT EXISTS local_work_one_distill ON local_work(checkout)
  WHERE status='prepared' AND kind='distill';

CREATE TABLE IF NOT EXISTS launches(
  id INTEGER PRIMARY KEY,
  checkout INTEGER NOT NULL REFERENCES checkouts(id),
  kind TEXT NOT NULL,
  agent TEXT NOT NULL,
  scope TEXT NOT NULL DEFAULT '[]',
  session TEXT,
  pid INTEGER,
  log TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('running','exited','stopped','failed')),
  exit_code INTEGER,
  requested_by TEXT NOT NULL,
  started_at TEXT NOT NULL,
  ended_at TEXT);


CREATE TABLE IF NOT EXISTS environments(
  checkout INTEGER PRIMARY KEY REFERENCES checkouts(id),
  state TEXT NOT NULL CHECK(state IN ('starting','ready','failed','stopped')),
  pid INTEGER,
  ports TEXT NOT NULL DEFAULT '[]',
  env TEXT NOT NULL DEFAULT '{}',
  product_digest TEXT,
  log TEXT,
  error TEXT,
  started_at TEXT,
  ended_at TEXT);

-- 每个身份一个浏览器，各检出共用；last_checkout 是最近一次交给的检出。
CREATE TABLE IF NOT EXISTS browser_instances(
  identity TEXT PRIMARY KEY,
  last_checkout INTEGER REFERENCES checkouts(id),
  port INTEGER NOT NULL,
  pid INTEGER,
  profile TEXT NOT NULL,
  headed INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL CHECK(state IN ('starting','ready','exited','crashed')),
  holder TEXT,
  started_at TEXT,
  exited_at TEXT,
  exit_code INTEGER,
  signal TEXT,
  log TEXT,
  crash_report TEXT,
  crashes TEXT NOT NULL DEFAULT '[]');

CREATE TABLE IF NOT EXISTS identity_events(
  id INTEGER PRIMARY KEY,
  checkout INTEGER NOT NULL REFERENCES checkouts(id),
  entry TEXT NOT NULL,
  identity TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('login','code')),
  work INTEGER REFERENCES local_work(id),
  recorded_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS fixture_runs(
  id INTEGER PRIMARY KEY,
  work INTEGER REFERENCES local_work(id),
  kind TEXT NOT NULL CHECK(kind IN ('recipe','adhoc')),
  name TEXT,
  scenario TEXT,
  params TEXT NOT NULL DEFAULT '{}',
  command TEXT NOT NULL,
  exit_code INTEGER,
  output TEXT,
  operator TEXT NOT NULL,
  started_at TEXT NOT NULL,
  finished_at TEXT);

-- 运行中经 env stop|start 停启的服务与提交或放弃时的自动恢复（restore）；ok=0 表示自动恢复没有完成；
-- scenarios 在提交时写入：服务停着期间执行的场景键。提交时随运行记录写进业务记录库的 work.services。
CREATE TABLE IF NOT EXISTS service_events(
  id INTEGER PRIMARY KEY,
  work INTEGER NOT NULL REFERENCES local_work(id),
  checkout INTEGER NOT NULL REFERENCES checkouts(id),
  service TEXT NOT NULL,
  action TEXT NOT NULL CHECK(action IN ('stop','start','restore')),
  ok INTEGER NOT NULL DEFAULT 1 CHECK(ok IN (0,1)),
  operator TEXT NOT NULL,
  at TEXT NOT NULL,
  note TEXT,
  scenarios TEXT NOT NULL DEFAULT '[]');
CREATE INDEX IF NOT EXISTS service_events_work ON service_events(work, id);
"""

# 业务记录：{id} 是自增主键的写法（SQLite 为 INTEGER PRIMARY KEY，PostgreSQL 为 BIGINT 标识列），其余两种库完全相同。
RECORDS_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS counters(name TEXT PRIMARY KEY, value BIGINT NOT NULL);

CREATE TABLE IF NOT EXISTS products(
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  created_by TEXT,
  machine TEXT,
  created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS machines(
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  addresses TEXT,
  peer_token TEXT,
  updated_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS work(
  id {id},
  product TEXT NOT NULL REFERENCES products(id),
  machine TEXT NOT NULL,
  origin TEXT NOT NULL,
  local_id BIGINT NOT NULL,
  seq BIGINT,
  kind TEXT NOT NULL CHECK(kind IN ('run','distill','merge','author','draft','atlas')),
  checkout TEXT NOT NULL,
  branch TEXT,
  environment TEXT,
  session TEXT,
  operator TEXT NOT NULL,
  implementer TEXT,
  implemented_by TEXT,
  independence TEXT,
  launch BIGINT,
  scope TEXT NOT NULL DEFAULT '[]',
  result TEXT,
  services TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL,
  ended_at TEXT,
  UNIQUE(machine, origin, local_id));
CREATE INDEX IF NOT EXISTS work_product ON work(product, kind);

CREATE TABLE IF NOT EXISTS results(
  id {id},
  product TEXT NOT NULL REFERENCES products(id),
  seq BIGINT NOT NULL,
  work BIGINT REFERENCES work(id),
  machine TEXT NOT NULL,
  checkout TEXT NOT NULL,
  branch TEXT,
  environment TEXT,
  file TEXT NOT NULL,
  scenario TEXT NOT NULL,
  fingerprint TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('agent','manual')),
  status TEXT NOT NULL CHECK(status IN ('pass','fail','blocked','skip','changed')),
  actual TEXT,
  finding TEXT,
  defect TEXT,
  note TEXT,
  reused_from BIGINT REFERENCES results(id),
  of_result BIGINT REFERENCES results(id),
  executor TEXT,
  implementer TEXT,
  implemented_by TEXT,
  independence TEXT CHECK(independence IN ('independent','self-check','undeclared')),
  marked_by TEXT,
  executed_at TEXT NOT NULL,
  cause TEXT,
  suspect_defect INTEGER NOT NULL DEFAULT 0,
  reservation TEXT,
  gap TEXT,
  UNIQUE(work, file, scenario));
CREATE INDEX IF NOT EXISTS results_lookup ON results(product, scenario, fingerprint);

CREATE TABLE IF NOT EXISTS evidence(
  product TEXT NOT NULL REFERENCES products(id),
  sha256 TEXT NOT NULL,
  machine TEXT NOT NULL,
  size BIGINT NOT NULL,
  name TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY(product, sha256, machine));
CREATE TABLE IF NOT EXISTS result_evidence(
  result BIGINT NOT NULL REFERENCES results(id),
  ordinal INTEGER NOT NULL,
  name TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  PRIMARY KEY(result, ordinal));

CREATE TABLE IF NOT EXISTS inbox(
  id {id},
  product TEXT NOT NULL REFERENCES products(id),
  kind TEXT NOT NULL CHECK(kind IN ('cases','sop')),
  filename TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  content TEXT NOT NULL,
  uploaded_by TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('pending','merged','rejected')),
  work BIGINT REFERENCES work(id),
  note TEXT,
  created_at TEXT NOT NULL,
  ended_at TEXT);

CREATE TABLE IF NOT EXISTS annotations(
  id {id},
  product TEXT NOT NULL REFERENCES products(id),
  file TEXT NOT NULL,
  target TEXT NOT NULL,
  text TEXT NOT NULL,
  gap TEXT,
  author TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('open','adopted','rejected')),
  note TEXT,
  created_at TEXT NOT NULL,
  resolved_at TEXT);

CREATE TABLE IF NOT EXISTS attention(
  id {id},
  product TEXT NOT NULL REFERENCES products(id),
  machine TEXT,
  checkout TEXT,
  kind TEXT NOT NULL,
  text TEXT NOT NULL,
  scenarios TEXT NOT NULL DEFAULT '[]',
  work BIGINT,
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  resolved_by TEXT,
  resolved_at TEXT,
  note TEXT,
  hold TEXT)
""" + ';' + DISPOSITIONS_DDL + ';' + NOTES_DDL + ';' + DEFINITIONS_DDL.format(table='definitions', kinds=DEFINITION_KINDS) \
    + ';' + ';'.join(RELEASES_DDL) + ';CREATE INDEX IF NOT EXISTS release_scenes_lookup ON release_scenes(scenario, fingerprint)' \
    + ';' + INFLIGHT_DDL + ';' + INFLIGHT_ORIGINS_DDL + ';' + DOUBTS_DDL + ';' + ';'.join(NOTION_PAGES_DDL) + ';' + ';'.join((*RULE_CHECKS_DDL, *GUIDE_DDL, *CHOICES_DDL, *SOURCE_CHECKS_DDL))

# 业务记录库中按产品区分的表（导入、核对与行数统计用）。
RECORD_TABLES = ('products', 'machines', 'work', 'results', 'evidence', 'result_evidence', 'inbox', 'choices', 'annotations', 'rule_checks', 'source_checks', 'guides', 'guide_checks', 'attention', 'dispositions',
                 'notes', 'definitions', 'releases', 'inflight', 'inflight_origins', 'doubts', 'notion_pages', 'counters', 'meta')
ID_COLUMN = {'sqlite': 'INTEGER PRIMARY KEY', 'postgres': 'BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY'}


def records_ddl(dialect):
    return [part.strip() for part in RECORDS_SCHEMA.replace('{id}', ID_COLUMN[dialect]).split(';')
            if part.strip() and not all(line.strip().startswith('--') for line in part.strip().splitlines())]


def now():
    return datetime.now(timezone.utc).isoformat()


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def loads(value, default=None):
    return default if value is None else json.loads(value)


# ---- 错误 ----

class RecordsError(APIError):
    """业务记录库的错误；lan_problems 是内网页面看到的说法（不含主机、端口与库名）。"""

    def __init__(self, status, code, problem, lan_problem=None, *, field='shared_database', **details):
        super().__init__(status, code, [dict(field=field, problem=problem)], **details)
        self.lan_problems = [dict(field=field, problem=lan_problem or problem)]


def where(shared):
    return f"主机 {shared['host']}，端口 {shared['port']}，库 {shared['dbname']}，用户 {shared['user']}"


def unreachable(shared, error=None):
    from .redaction import redact
    reason = str(error).splitlines()[0] if error and str(error).splitlines() else ''
    detail = f'：{reason}' if reason else ''
    problem = redact((f'连不上共享库（{where(shared)}）' + detail
                      + '。业务记录只存在共享库里，没有离线队列与本地缓存；恢复后重新运行这条命令').encode(), ()).decode()
    return RecordsError(503, 'database-unreachable',
                        problem,
                        '连不上共享库，业务记录暂时无法读写；恢复后刷新页面')


def version_error(found, project, *, shared):
    command = ['sop-board', 'database', 'upgrade', '--project',
               project.name if project is not None else '<已配置目标库的项目>']
    if project is not None:
        command += ['--data', str(project.data.parent)]
    command = shlex.join(command)
    known = isinstance(found, int)
    target = '共享业务库' if shared else '本机业务库'
    summary = f'{target}的格式为 {found if known else "未知"}，本机 sop-board 支持格式 {VERSION}。'
    if known and found > VERSION:
        action = f'先更新 sop-board，再核对库版本（升级命令：{command}）。'
    elif found is None and shared:
        action = f'空共享库用 sop-board init --new 建表，现有库的升级命令是 {command}。'
    elif found in UPGRADES:
        action = f'由维护者核对在用看板和未提交的运行后执行 {command}。' if shared else f'运行 {command}。'
    else:
        action = f'{command} 没有可用的升级路径，请联系维护者。'
    return RecordsError(409, 'database-version', summary + action, summary + '请联系维护者。',
                        field='database', current_version=found if known else None, expected_version=VERSION,
                        upgrade_command=command)


class ProductUnbound(RecordsError):
    def __init__(self, project):
        super().__init__(409, 'product-unbound',
                         f'项目 {project.name} 的 config.yaml 写了 shared_database，但还没有绑定产品：'
                         f'使用设置接口加入或新建产品，或运行 sop-board init {project.name} 列出产品，问使用者后用 --join <ID> 加入或 --new 新建；要回到本机库可在设置接口断开',
                         '这个项目还没有绑定共享库里的产品')


# ---- 行与连接 ----

class Row(dict):
    """两种库统一的行：按列名或位置取值，dict(row) 得到普通字典。"""

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return dict.__getitem__(self, key)


def _sqlite_row(cursor, values):
    return Row(zip([column[0] for column in cursor.description], values))


def _pg_rows(cursor):
    names = [column.name for column in cursor.description] if cursor.description else []
    return lambda values: Row(zip(names, values))


class DB:
    """一份 SQL 两种库：SQL 一律用 ? 占位，PostgreSQL 时转成 %s。"""

    def __init__(self, connection, dialect, shared=None):
        self.connection, self.dialect, self.shared = connection, dialect, shared

    def execute(self, sql, params=()):
        if self.dialect == 'sqlite':
            return self.connection.execute(sql, params)
        import psycopg
        if params:
            sql = sql.replace('%', '%%').replace('?', '%s')
        try:
            return self.connection.execute(sql, tuple(params) if params else None)
        except psycopg.OperationalError as error:
            if error.sqlstate and not error.sqlstate.startswith('08') and not self.connection.broken:
                raise
            raise unreachable(self.shared, error) from error

    def one(self, sql, params=()):
        return self.execute(sql, params).fetchone()

    def all(self, sql, params=()):
        return self.execute(sql, params).fetchall()

    def value(self, sql, params=()):
        row = self.one(sql, params)
        return None if row is None else row[0]

    def insert(self, sql, params=()):
        """INSERT … RETURNING id；冲突忽略时返回 None。"""
        row = self.one(sql + ' RETURNING id', params)
        return None if row is None else row['id']

    def next_seq(self):
        """业务记录库的统一递增序号：结果、标注与运行记录共用。行锁使序号顺序与提交顺序一致。"""
        return self.value("UPDATE counters SET value=value+1 WHERE name='seq' RETURNING value")

    def lock_sequence(self):
        """在读取要更新的业务记录前串行化事务，沿用分配序号时的同一把锁。"""
        if self.dialect == 'postgres':
            self.one("SELECT value FROM counters WHERE name='seq' FOR UPDATE")


class Lock:
    """看板线程与本机命令共用的可重入跨进程锁。"""

    def __init__(self, path):
        self.path = Path(path)
        self.mutex = threading.RLock()
        self.depth = 0
        self.fd = None

    def __enter__(self):
        self.mutex.acquire()
        try:
            if self.depth == 0:
                self.fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
                fcntl.flock(self.fd, fcntl.LOCK_EX)
            self.depth += 1
            return self
        except BaseException:
            if self.fd is not None and self.depth == 0:
                os.close(self.fd)
                self.fd = None
            self.mutex.release()
            raise

    def __exit__(self, *error):
        self.depth -= 1
        if self.depth == 0:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)
            self.fd = None
        self.mutex.release()


def sqlite_connect(path, *, mode=None):
    db = sqlite3.connect(f'{path.as_uri()}?mode={mode}' if mode else path, uri=bool(mode), timeout=30)
    db.row_factory = _sqlite_row
    db.execute('PRAGMA foreign_keys=ON')
    return db


def pg_connect(shared, *, timeout=5):
    """连接共享库：优先使用配置的 password，否则由 libpq 从 ~/.pgpass 或 PGPASSFILE 读取。"""
    import psycopg
    try:
        return psycopg.connect(host=shared['host'], port=shared['port'], dbname=shared['dbname'], user=shared['user'],
                               **({'password': shared['password']} if 'password' in shared else {}),
                               connect_timeout=timeout, autocommit=True, row_factory=_pg_rows, application_name='sop-board')
    except psycopg.Error as error:
        if getattr(error, 'sqlstate', None) in ('28P01', '28000') or any(text in str(error) for text in ('password authentication failed', 'no password supplied')):
            raise RecordsError(503, 'database-authentication', f'共享库认证失败（{where(shared)}）', '共享库认证失败') from None
        raise unreachable(shared, error) from None


def records_version(connection):
    row = connection.execute("SELECT value FROM meta WHERE key='format'").fetchone()
    return int(row[0]) if row and str(row[0]).isascii() and str(row[0]).isdigit() else 'unknown'


def pg_version(connection):
    """共享库记录的表结构版本；空库（没有 meta 表）返回 None。"""
    # to_regclass 不存在时返回 NULL，不会让所在事务失败。
    if connection.execute("SELECT to_regclass('meta')").fetchone()[0] is None:
        return None
    return records_version(connection)


def sqlite_version(connection):
    if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone() is None:
        return None
    return records_version(connection)


def check_local_version(connection, path):
    version = connection.execute('PRAGMA user_version').fetchone()[0]
    tables = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone()
    if tables and version != LOCAL_VERSION:
        from .config import ProjectFormat
        raise ProjectFormat(f'本机库 {path} 的格式 {version} 不是当前格式 {LOCAL_VERSION}：不读取、不迁移。'
                            '把 board.sqlite3（连同 -wal、-shm）移走后重新启动看板即重建；配了共享库时业务记录不受影响')
    return tables


def require_shared_config(project):
    if project.shared_invalid:
        raise RecordsError(422, 'shared-database-invalid', 'config.yaml 的 shared_database 不合格：' + '；'.join(
            f"{p['field']} {p['problem']}" for p in project.problems if p['field'].startswith('shared_database')),
            '这个项目的共享库配置不合格')
    return project.shared


def work_in_progress(connection):
    """这台机器上还没提交也没放弃、按旧场景键（<文件>#<编号>）准备的运行与沉淀。场景键改成编号（格式 12）之后它们的运行材料
    对不上，升级前要先结束；按编号准备的（升级之后的）不拦。"""
    return [dict(id=row['id'], kind=row['kind']) for row in connection.execute(
        "SELECT id, kind, scope FROM local_work WHERE status='prepared' AND kind IN ('run', 'distill') ORDER BY id").fetchall()
        if scope_files([row['scope']])]


def require_no_work_in_progress(connection, *, dry_run):
    pending = work_in_progress(connection)
    if pending and not dry_run:
        names = '、'.join(f"{'运行' if item['kind'] == 'run' else '沉淀'} #{item['id']}" for item in pending)
        raise APIError(409, 'work-in-progress', [dict(
            field='work', problem=f'这台机器上还有升级前准备的{names}：场景键改成场景编号后它们的材料对不上。'
            '先用 sop-board run abandon --run <编号> 放弃（已登记的结论保留），升级后重新准备')], pending=pending)
    return pending


def tidy_local_state(connection, *, dry_run, files=()):
    """升级的本机步骤：整理执行命令的这台机器上、所选项目的本机状态（本机状态格式仍为 8），幂等。
    - 本机运行摘要里没有环境的（升级前准备的运行）记为“本机”，并去掉不再使用的摘要字段；
    - 准备范围里没有指纹的进行中沉淀（升级前准备的）标为放弃：测试文件与 guard.json 原样保留，重新 distill prepare 后提交；
    - 删掉不再使用的 local_fixes 表，以及 local_work 上不再使用的 fix、snapshot、product_digest 列；
    - 本机运行、启动、配方留痕与服务停启记录里的旧场景键（<文件>#<编号>）改成编号，files 是业务记录里出现过的场景文件名。
    预演只列出计划，不改动。"""
    rekeyed = rekey_local_state(connection, set(files), dry_run=dry_run)
    runs, distills = [], []
    for row in connection.execute("SELECT id, kind, status, scope, result FROM local_work WHERE kind IN ('run', 'distill')").fetchall():
        if row['kind'] == 'run':
            summary = loads(row['result'], {}) if row['result'] else {}
            if not isinstance(summary, dict):
                summary = {}
            if 'environment' in summary and not any(field in summary for field in OBSOLETE_SUMMARY_FIELDS):
                continue
            summary.setdefault('environment', '本机')
            for field in OBSOLETE_SUMMARY_FIELDS:
                summary.pop(field, None)
            runs.append(row['id'])
            if not dry_run:
                connection.execute('UPDATE local_work SET result=? WHERE id=?', (dumps(summary), row['id']))
        elif row['status'] == 'prepared' and any(
                not isinstance(item, dict) or 'fingerprint' not in item for item in loads(row['scope'], [])):
            distills.append(row['id'])
            if not dry_run:
                connection.execute("UPDATE local_work SET status='abandoned', ended_at=? WHERE id=?", (now(), row['id']))
    dropped = [row['name'] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='local_fixes'").fetchall()]
    columns = [row['name'] for row in connection.execute('PRAGMA table_info(local_work)').fetchall()
               if row['name'] in ('fix', 'snapshot', 'product_digest')]
    if not dry_run:
        for name in dropped:
            connection.execute(f'DROP TABLE {name}')
        for name in columns:
            connection.execute(f'ALTER TABLE local_work DROP COLUMN {name}')
    notes = [f"放弃了升级前准备的沉淀 #{work}（测试文件与 guard.json 原样保留）：重新 sop-board distill prepare 后提交"
             for work in distills]
    return dict(runs=runs, abandoned_distills=distills, dropped_tables=dropped, dropped_columns=columns, rekeyed=rekeyed, notes=notes)


def rekey_local_state(connection, files, *, dry_run):
    """本机状态里的旧场景键改成编号；返回各表改动的行数。文件名除了业务记录里出现过的，另取本机运行与启动范围里的。"""
    files = set(files) | scope_files(row['scope'] for row in connection.execute(
        "SELECT scope FROM local_work WHERE kind IN ('run', 'distill')").fetchall())
    files |= scope_files(row['scope'] for row in connection.execute('SELECT scope FROM launches').fetchall())
    changed = {}
    for table, columns in (('local_work', ('scope', 'result')), ('launches', ('scope',)), ('service_events', ('scenarios',))):
        # 规则引用也含 #，场景编写与核对的范围不是场景键。
        where = " WHERE kind!='draft'" if table == 'local_work' else ''
        for row in connection.execute(f'SELECT id, {", ".join(columns)} FROM {table}{where}').fetchall():
            rewritten = {column: bare_keys(loads(row[column]), files) for column in columns if row[column] is not None}
            rewritten = {column: value for column, value in rewritten.items() if value != loads(row[column])}
            if rewritten:
                changed[table] = changed.get(table, 0) + 1
            if not dry_run:
                for column, value in rewritten.items():
                    connection.execute(f'UPDATE {table} SET {column}=? WHERE id=?', (dumps(value), row['id']))
    for row in connection.execute('SELECT id, scenario FROM fixture_runs WHERE scenario IS NOT NULL').fetchall():
        rewritten = bare_keys(row['scenario'], files)
        if rewritten != row['scenario']:
            changed['fixture_runs'] = changed.get('fixture_runs', 0) + 1
            if not dry_run:
                connection.execute('UPDATE fixture_runs SET scenario=? WHERE id=?', (rewritten, row['id']))
    # 运行目录里的本机进度（progress.json 与未确认的 progress.pending.json）按场景键记裁决与进行中的场景，同样改成编号；
    # 不改的话，运行记录页把旧运行的场景数算成两倍，已裁决的也列成尚未裁决。
    from .progress import FILE, PENDING, atomic_json
    for row in connection.execute("SELECT dir FROM local_work WHERE kind='run'").fetchall():
        for name in (FILE, PENDING):
            path = Path(row['dir']) / name
            try:
                value = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            rewritten = bare_keys(value, files)
            if rewritten != value:
                changed['progress'] = changed.get('progress', 0) + 1
                if not dry_run:
                    atomic_json(path, rewritten)
    return changed


def upgrade_records(project, *, dry_run=False):
    """显式升级选定的业务库，串行执行并在取锁后读取版本；再整理这台机器上本项目的本机状态（tidy_local_state）。"""
    shared = require_shared_config(project)
    path = project.data / 'board.sqlite3'

    def upgrade(db, current):
        target = current
        steps, statements = [], []
        while target != VERSION:
            if target not in UPGRADES:
                raise version_error(current, project, shared=bool(shared))
            description, ddl = UPGRADES[target]
            steps.append(dict(from_version=target, to_version=target + 1, description=description))
            statements.append((target + 1, ddl))
            target += 1
        if not dry_run:
            for version, ddl in statements:
                for statement in ddl:
                    if callable(statement):
                        statement(db)
                    else:
                        db.execute(statement.replace('{id}', ID_COLUMN[db.dialect]))
                db.execute("UPDATE meta SET value=? WHERE key='format'", (str(version),))
        return dict(ok=True, database='postgresql' if shared else 'sqlite', current_version=current,
                    target_version=target, dry_run=dry_run, steps=steps,
                    # 旧场景键的文件部分只认业务记录里出现过的场景文件名；预演时库还没升级，同样读得到。
                    files=sorted(scenario_files(db)) if current is not None else [])

    if shared:
        import psycopg
        pending = []
        if path.exists():
            with closing(sqlite_connect(path, mode='ro')) as local:
                check_local_version(local, path)
                pending = require_no_work_in_progress(local, dry_run=dry_run)
        try:
            with pg_connect(shared) as connection:
                if dry_run:
                    result = upgrade(DB(connection, 'postgres', shared), pg_version(connection))
                else:
                    with connection.transaction():
                        connection.execute(f'SELECT pg_advisory_xact_lock({RECORDS_LOCK})')
                        result = upgrade(DB(connection, 'postgres', shared), pg_version(connection))
        except psycopg.OperationalError as error:
            if not error.sqlstate or error.sqlstate.startswith('08'):
                raise unreachable(shared, error) from error
            raise
        # 共享库已是当前格式时本机步骤照常执行：共用这个库的每台机器各运行一次，整理自己的本机状态。
        files = result.pop('files')
        result.update(local=None, work_in_progress=pending)
        if path.exists():
            with closing(sqlite_connect(path, mode='ro' if dry_run else 'rw')) as local, local:
                local.execute('BEGIN' if dry_run else 'BEGIN IMMEDIATE')
                check_local_version(local, path)
                result['local'] = tidy_local_state(local, dry_run=dry_run, files=files)
        return result
    if not path.exists():
        raise version_error(None, project, shared=False)
    with closing(sqlite_connect(path, mode='ro' if dry_run else 'rw')) as connection, connection:
        connection.execute('BEGIN' if dry_run else 'BEGIN IMMEDIATE')
        check_local_version(connection, path)
        pending = require_no_work_in_progress(connection, dry_run=dry_run)
        result = upgrade(DB(connection, 'sqlite'), sqlite_version(connection))
        result.update(local=tidy_local_state(connection, dry_run=dry_run, files=result.pop('files')), work_in_progress=pending)
        return result


def create_records(db, *, created_by):
    """在空的业务记录库中按当前版本建表；只由 init --new（共享库）与新建本机数据库（SQLite）调用。"""
    for statement in records_ddl(db.dialect):
        db.execute(statement)
    db.execute("INSERT INTO meta(key, value) VALUES ('format', ?) ON CONFLICT DO NOTHING", (str(VERSION),))
    db.execute("INSERT INTO meta(key, value) VALUES ('created_by', ?) ON CONFLICT DO NOTHING", (created_by or '',))
    db.execute("INSERT INTO counters(name, value) VALUES ('seq', 0) ON CONFLICT DO NOTHING")


class Pool:
    """共享库连接的复用：看板每 15 秒轮询一次，CLI 一条命令里多次读写，都不必每次重连。"""

    def __init__(self, shared, size=4):
        self.shared, self.size = shared, size
        self.idle, self.guard = [], threading.Lock()

    def take(self):
        """返回 (连接, 是否须核对)：新连接或闲置超过 5 秒的连接要先核对（同时起到探活作用，共享库重启后旧连接在这里被换掉）。"""
        while True:
            with self.guard:
                item = self.idle.pop() if self.idle else None
            if item is None:
                return pg_connect(self.shared), True
            connection, since = item
            if connection.closed or connection.broken:
                continue
            return connection, time.monotonic() - since > 5

    def discard(self, connection):
        try:
            connection.close()
        except Exception:  # noqa: BLE001
            pass

    def give(self, connection):
        if connection.closed or connection.broken:
            return
        from psycopg import pq
        if connection.info.transaction_status != pq.TransactionStatus.IDLE:
            try:
                connection.rollback()
            except Exception:  # noqa: BLE001
                connection.close()
                return
        with self.guard:
            if len(self.idle) < self.size:
                self.idle.append((connection, time.monotonic()))
                return
        connection.close()

    def close(self):
        with self.guard:
            items, self.idle = self.idle, []
        for connection, _ in items:
            connection.close()


class Store:
    """项目的数据库访问。local()/local_tx() 是本机状态库；records()/records_tx() 是业务记录库。"""

    def __init__(self, project):
        self.project = project
        self.data = Path(project.data)
        self.path = self.data / 'board.sqlite3'
        self.lock = Lock(self.data / '.lock')
        self.created_files = []
        self.pool, self.pool_key = None, None
        self.machine_ready = set()
        with self.local() as db:
            tables = check_local_version(db, self.path)
            db.execute('PRAGMA journal_mode=WAL')
            if not tables:
                with self.lock, db:
                    db.execute('BEGIN IMMEDIATE')
                    if not check_local_version(db, self.path):
                        for statement in [s for s in LOCAL_SCHEMA.split(';') if s.strip()]:
                            db.execute(statement)
                        records = DB(db, 'sqlite')
                        create_records(records, created_by=None)
                        db.execute("INSERT INTO meta(key, value) VALUES ('instance', ?) ON CONFLICT DO NOTHING", (uuid.uuid4().hex,))
                        db.execute('INSERT INTO products(id, name, created_by, created_at) VALUES (?,?,?,?) ON CONFLICT DO NOTHING',
                                   (LOCAL_PRODUCT, project.name, None, now()))
                        db.execute(f'PRAGMA user_version={LOCAL_VERSION}')
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='launches_running_three'").fetchone():
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    db.execute('DROP INDEX IF EXISTS launches_one_running')
                    db.execute('DROP INDEX IF EXISTS launches_running_lane')
                    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS launches_running_three "
                               "ON launches(checkout, CASE WHEN kind IN ('check','guide') THEN kind ELSE 'run' END) WHERE status='running'")
            self.origin = db.execute("SELECT value FROM meta WHERE key='instance'").fetchone()[0]

    # ---- 本机状态库 ----

    @contextmanager
    def local(self):
        db = sqlite_connect(self.path)
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def local_tx(self):
        with self.lock, self.local() as db:
            db.execute('BEGIN IMMEDIATE')
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    # ---- 业务记录库 ----

    @property
    def shared(self):
        return getattr(self.project, 'shared', None)

    @property
    def product(self):
        """业务记录所属的产品：没配共享库时项目自己就是产品（local）；配了共享库时取 project.json 的绑定。"""
        if not require_shared_config(self.project):
            return LOCAL_PRODUCT
        binding = self.project.binding()
        if not binding:
            raise ProductUnbound(self.project)
        return binding['id']

    @property
    def machine(self):
        from .config import machine
        return machine(self.data.parent)

    def product_name(self):
        binding = self.project.binding() if self.shared else None
        return binding['name'] if binding else self.project.name

    def _pool(self):
        key = json.dumps(self.shared, sort_keys=True)
        if self.pool_key != key:
            if self.pool:
                self.pool.close()
            self.pool, self.pool_key = Pool(self.shared), key
        return self.pool

    @contextmanager
    def _shared_connection(self):
        """取一个共享库连接：新连接与闲置过的连接先核对表结构版本与产品（版本不符返回 database-version）。"""
        import psycopg
        product = self.product
        pool = self._pool()
        for attempt in (1, 2):
            connection, check = pool.take()
            if not check:
                break
            try:
                found = pg_version(connection)
                row = connection.execute('SELECT 1 FROM products WHERE id=%s', (product,)).fetchone() if found == VERSION else None
            except psycopg.OperationalError as error:
                pool.discard(connection)
                if attempt == 2:
                    raise unreachable(self.shared, error) from error
                continue
            if found != VERSION:
                pool.discard(connection)
                raise version_error(found, self.project, shared=True)
            if row is None:
                pool.give(connection)
                raise RecordsError(404, 'product-not-found',
                                   f'绑定的产品 {product} 在共享库（{where(self.shared)}）中不存在；'
                                   f'核对 config.yaml 是否指向正确的共享库；使用设置接口选择产品，或运行 sop-board init {self.project.name} 列出产品后用 --join <ID>/--new 重新绑定',
                                   '这个项目绑定的产品在共享库中不存在')
            break
        try:
            yield DB(connection, 'postgres', self.shared)
        finally:
            pool.give(connection)

    def _check_records_version(self, db):
        found = sqlite_version(db)
        if found != VERSION:
            raise version_error(found, self.project, shared=False)

    @contextmanager
    def records(self):
        if not require_shared_config(self.project):
            db = sqlite_connect(self.path)
            try:
                self._check_records_version(db)
                yield DB(db, 'sqlite')
            finally:
                db.close()
            return
        with self._shared_connection() as db:
            yield db

    @contextmanager
    def records_tx(self):
        """业务记录的一个事务。SQLite 靠本机文件锁串行；PostgreSQL 靠事务、唯一约束与序号行锁，多台机器可以同时写。"""
        if not require_shared_config(self.project):
            with self.lock:
                db = sqlite_connect(self.path)
                try:
                    self._check_records_version(db)
                    db.execute('BEGIN IMMEDIATE')
                    wrapped = DB(db, 'sqlite')
                    machine = self._ensure_machine(wrapped)
                    yield wrapped
                    db.commit()
                    self.machine_ready.add(machine)
                except BaseException:
                    db.rollback()
                    raise
                finally:
                    db.close()
            return
        import psycopg
        with self._shared_connection() as db:
            try:
                with db.connection.transaction():
                    machine = self._ensure_machine(db)
                    yield db
                self.machine_ready.add(machine)
            except psycopg.OperationalError as error:
                raise unreachable(self.shared, error) from error

    def _ensure_machine(self, db):
        machine = self.machine
        key = (self.pool_key, machine['id'])
        if key not in self.machine_ready:
            db.execute('INSERT INTO machines(id, name, addresses, peer_token, updated_at) VALUES (?,?,NULL,NULL,?) ON CONFLICT DO NOTHING',
                       (machine['id'], machine['name'], now()))
        return key

    def close(self):
        if self.pool:
            self.pool.close()

    # ---- 证据 ----

    def evidence_root(self):
        return self.data.parent / 'evidence'

    def evidence_path(self, sha):
        return self.evidence_root() / sha[:2] / sha

    def put_evidence(self, raw, name='', also=()):
        """把证据文件按内容存进本机证据目录（幂等，原子写入）；返回保存的字节的 sha256。
        文本证据（含压缩包里的文本）先按项目的遮蔽清单（加上运行绑定的来源变量 also）遮蔽凭据取值与已保存的共享库密码，
        图片与视频保持原字节。"""
        from .redaction import response_bytes
        from .evidence_types import content_type
        kind = content_type(name) if name else 'application/octet-stream'
        if raw.startswith(b'PK\x03\x04'):
            kind = 'application/zip'
        raw = response_bytes(raw, kind, sorted(self.project.credential_names(also)), local=True)
        sha = hashlib.sha256(raw).hexdigest()
        path = self.evidence_path(sha)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(f'.{sha}.{os.getpid()}.{threading.get_ident()}')
            temporary.write_bytes(raw)
            os.replace(temporary, path)
        return sha

    def index_evidence(self, db, sha, size, name):
        """证据索引：sha256、大小、名称、产出机器（本机）。"""
        db.execute('INSERT INTO evidence(product, sha256, machine, size, name, created_at) VALUES (?,?,?,?,?,?) ON CONFLICT DO NOTHING',
                   (self.product, sha, self.machine['id'], size, name, now()))

    def save_evidence(self, db, raw, name):
        sha = self.put_evidence(raw, name)
        self.index_evidence(db, sha, self.evidence_path(sha).stat().st_size, name)
        return sha

    def has_evidence(self, sha):
        return self.evidence_path(sha).is_file()

    def read_evidence(self, sha):
        return self.evidence_path(sha).read_bytes()
