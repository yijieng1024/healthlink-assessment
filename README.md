# HealthLink assessment

HealthLink is a fictional patient portal demo. This repository holds two independent tasks with no shared code:

| Folder | What it is |
| --- | --- |
| [healthlink-booking](healthlink-booking/README.md) | Angular frontend + FastAPI backend |
| [automation-task](automation-task/README.md) | Python command-line automation |

[DECISIONS.md](DECISIONS.md) explains the main choices and why, and [how AI was used and checked](DECISIONS.md#how-ai-was-used-and-checked).

## What you need
- Git, and Docker with Compose 2.24 or later (Docker Desktop on Windows and macOS), running.
- Ports 8000 and 8088 free. To use others, change `ports` in `docker-compose.yml`.
- Only to run without Docker: Python 3.14, and Node 24.15+ or 26 for the frontend. On Windows, if `python` is not found, use `py -3.14` in its place.

## Run with Docker
From this folder:

```bash
docker compose up --build            # frontend on http://localhost:8088, backend on http://localhost:8000
docker compose run --rm automation   # runs the automation once and exits
docker compose down
```

Log in with `john@example.com` / `demo1234`. The first automation run downloads every document and takes about five minutes. The READMEs in each folder explain the rest, including the tests.

## Run without Docker
Both tasks also run without Docker. You need Python 3.14, and for the booking frontend only, Node 24.15+ or 26. The steps are in each folder's README:

- [healthlink-booking: Run without Docker](healthlink-booking/README.md#run-without-docker). The app then opens at http://localhost:4200 instead of 8088. Stop the Docker version first (`docker compose down`), because both use port 8000.
- [automation-task: Run without Docker](automation-task/README.md#run-without-docker).

## Next steps (not built)
These are ideas only.

- HealthLink: a doctor view to see their schedule, set their own availability and mark consultations completed. Left out because this portal is for patients.
- HealthLink: appointment reminders, and an `HttpOnly` cookie for the login token before production.
- Automation: match the approvals with a pharmacy's own product list, and send a monthly alert for new products and registrations close to expiry.
- Automation: load meetings before January 2025, so older registrations can be found too.
