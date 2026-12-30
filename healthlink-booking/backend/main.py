from fastapi import FastAPI

app = FastAPI(title="HealthLink")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
