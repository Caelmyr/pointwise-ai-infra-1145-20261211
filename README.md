# ParityDock

An offline handover station for parity-audited tensor payloads from a shadow inference run.

## 本机 Python 测试与 CLI 探测

```sh
export PYTHONPATH=src
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
pytest -q
python3 -m paritydock demo
python3 -m paritydock bench --count 512 --runs 4
python3 -m paritydock fuzz --seed 31 --rounds 20
```

The demo reports a pulse from six expected tensors, books the combined worker route, delivers the six payloads, and reads their original bytes back. For a saved rehearsal use a clean shell database and the checked-in hardware traces.

```sh
p() { python3 -m paritydock --db "$dock" "$@"; }
dock=$(mktemp)
p open '{"run":"shadow","start":10,"stop":15}'
p slots @examples/roster.json
p capture-marks @examples/marks.json
p capture-busy @examples/idle.json
p seal '{"run":"shadow"}'
p diagnose '{"run":"shadow"}'
p book '{"run":"shadow","ticket":"daily","limit_bps":5000}'
p stage '{"load":"rack","ticket":"daily"}'
p dispatch '{"load":"rack","expected":1,"dispatch":"day-one"}'
p fetch '{"dispatch":"day-one"}'
p queue '{}'
```

`examples/blind.json` is a second recorder capture on the same roster. Load it instead of `idle.json` into a fresh database to compare reports. `withdraw-two.json` and `withdraw-three.json` are supplier amendment bodies for the staged `rack`, each applied to a separate fresh rehearsal.

## 两份相同仪表盘报表的不同实物依据

两份报表的仪表盘数字完全相同（8 个张量、2 个正脉冲、bank-b 写忙 1 个 tick），但写忙区间落在不同物理位置：

- `idle.json` 的写忙区间是 `[12,13)`，tick 12 在 bank-b 没有张量，因此不产生读数，`b2` 仍为 `clear`，全包故障占比区间为 `[1/4, 1/4]`。
- `blind.json` 的写忙区间是 `[13,14)`，正好覆盖真实张量 `b2`（bank-b, tick 13）。该位置没有正脉冲，而写忙期间缺失脉冲不能证明成功，所以 `b2` 为 `unknown` 并带 `busy_span:[13,14)`；全包最紧保守区间变为 `[1/4, 3/8]`，单看 bank-b 为 `[1/2, 3/4]`。没有张量的位置永远不会被当成读数、计入分母或变成 `unknown`。

`diagnose` 的 `lower` 只数正脉冲证实的故障，`upper` 再加上写忙区间内无法证伪的 `unknown`；正脉冲即使在写忙时也确立故障。可用 `juxtapose` 直接对比两个 run 的 `changed_findings`（`b2: clear → unknown`）与各自的 seal。

## 值班交接操作 `shift`

`shift` 输入当班的 `run`、`limit_bps` 和稳定的请求身份 `dispatch`，在一个事务内自动完成预订、上架和交割，并持久化请求意图：重试同一请求只回原记录、不会重复交割，复用同一 `dispatch` 身份但改参数会冲突报错。它保留原有的 `book`、`stage`、`dispatch` 给指定路线的操作者。

- 默认 `split`：把每个**当前成员**合格的整 bank 各自交给该 bank 的独立 worker（保留独立核验能力），不合格的 bank 暂缓且不写任何包，联合 worker 拿不到全套。
- `policy:"joint"`：当且仅当全套当前成员满足上限时，合并成一份交给联合 worker，便于联机核验尽快拿全套；独立 worker 无法消费联合包。
- 没有合格物料时一律留待核，不写空包、不入队、不生成回执。回复同时给出未选承诺 `alternative` 的资格与代价。

`blind.json` 在 5000 bps（每份包最多半数可能故障）下：默认 `split` 只交割 bank-a（0/4），暂缓 bank-b（上界 3/4 > 1/2）；另一种合规方式 `joint` 可把全套（上界 3/8 ≤ 1/2）一次交给联合 worker，代价是独立 worker 失去按 bank 核验的能力。`dispatch` 始终按**本次真正交割的成员**重新评级，边界相等（如 3/6 = 1/2）仍可交付；撤料后若超限则整包回滚，仓内分配、队列、送达索引均无新提交。

```sh
# 隔离运行（示例 JSON 为不可信数据，-I 忽略 cwd 与 PYTHONPATH 注入）
python3 -I scripts/pdock.py --db "$dock" shift \
  '{"run":"shadow","limit_bps":5000,"dispatch":"night"}'
python3 -I scripts/pdock.py --db "$dock" queue '{"bank":"bank-a"}'
python3 -I scripts/pdock.py --db "$dock" fetch \
  '{"dispatch":"night-bank-a","bank":"bank-a"}'
```

## 可复制的离线核验

`scripts/rehearse.sh` 用 Python 3.11 标准库离线走通完整链路：两份同仪表盘报表的诊断差异、`shift` 两种承诺、真实 `queue`/`fetch` 回执与幂等重试、以及 `withdraw-three.json`（拒收并回滚）和 `withdraw-two.json`（3/6 边界相等仍交付）两个独立仓库。`scripts/pdock.py` 是配合 `python3 -I` 的入口包装，脚本目录与示例数据目录分开。

```sh
./scripts/rehearse.sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v
```

The HTTP service uses the same actions. Run `python3 -m paritydock --db /tmp/dock-http.sqlite serve --port 23343`, then inspect `GET /routes` and `GET /healthz`. For example, `POST /dock/diagnose` accepts `{"run":"shadow"}`. `docs/SPEC.md` describes the device and worker contracts.

## 可选 Docker Compose 部署

`docker compose up --build`. The service uses port 23343 and stores its SQLite database inside the single container by default.
