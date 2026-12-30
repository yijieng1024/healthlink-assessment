# HealthLink assessment

HealthLink is a fictional patient portal demo. This repository holds two independent tasks with no shared code:

| Folder | What it is |
| --- | --- |
| [healthlink-booking](healthlink-booking/README.md) | Angular frontend + FastAPI backend |
| [automation-task](automation-task/README.md) | Python command-line automation |

```bash
docker compose up --build            # frontend on http://localhost:8088, backend on http://localhost:8000
docker compose run --rm automation   # runs the automation once and exits
docker compose down
```
