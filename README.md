# Kestrel · Supply Chain Control Tower

A local, evidence-first operations dashboard for the Kestrel FDE assignment. Python 3.12+, a modern browser, no signup or API key required for the core application. No third-party Python packages.

## Run

Supply the original assignment database (not committed):

```bash
python3 run.py --db /absolute/path/to/FDE_Assignment_Pack_Kestrel_v1.1/data/kestrel_ops.db
```

Open http://127.0.0.1:8787. First startup builds a disposable reporting cache. The original database is opened read-only. See `DECISIONS.md` for scope, definitions and limits.

## Validation

```bash
python3 -m unittest discover -s tests -v
```
