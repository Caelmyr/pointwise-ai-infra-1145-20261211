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

The HTTP service uses the same actions. Run `python3 -m paritydock --db /tmp/dock-http.sqlite serve --port 23343`, then inspect `GET /routes` and `GET /healthz`. For example, `POST /dock/diagnose` accepts `{"run":"shadow"}`. `docs/SPEC.md` describes the device and worker contracts.

## 可选 Docker Compose 部署

`docker compose up --build`. The service uses port 23343 and stores its SQLite database inside the single container by default.
