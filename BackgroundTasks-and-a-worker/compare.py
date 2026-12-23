"""Compare two FastAPI 202 responses using a private, single-shop fixture."""

import asyncio
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import BackgroundTasks, FastAPI, HTTPException, Response
from first_worker import local
from httpx import ASGITransport, AsyncClient


def forecast_app(database, revision, use_callback):
    app = FastAPI()

    @app.post("/forecast", status_code=202)
    def approve(tasks: BackgroundTasks, response: Response):
        saved = local.approve(database, revision)
        if saved["state"] != "pending":
            raise HTTPException(409, "Check the saved request")
        if use_callback:
            tasks.add_task(local.work, database, revision)
        response.headers["Location"] = "/forecast"
        return saved

    @app.get("/forecast")
    def status():
        return local.status(database, revision)

    return app


async def send_request(database, revision, use_callback):
    app = forecast_app(database, revision, use_callback)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        accepted = await client.post("/forecast")
        assert accepted.status_code == 202 and accepted.json()["state"] == "pending"
        # The response body is a snapshot. Query the same job after post() returns.
        current = await client.get(accepted.headers["Location"])
        assert current.status_code == 200
        state = current.json()["state"]
        assert state == ("succeeded" if use_callback else "pending")
        print(f"POST 202 pending -> GET 200 {state}", flush=True)


def api_process(database, revision, use_callback):
    asyncio.run(send_request(database, revision, use_callback))


def compare(use_callback):
    with TemporaryDirectory() as directory:
        database = Path(directory) / "forecast.sqlite"
        revision = local.init(database)
        print("BackgroundTasks" if use_callback else "Separate worker", flush=True)
        api = get_context("spawn").Process(
            target=api_process, args=(database, revision, use_callback)
        )
        api.start()
        api.join(timeout=30)
        if api.is_alive():
            api.terminate()
            api.join()
            raise TimeoutError("API process did not exit")
        if api.exitcode != 0:
            raise RuntimeError("API process failed")

        # The original API process no longer exists. Only the SQLite file remains.
        if not use_callback:
            assert local.status(database, revision)["state"] == "pending"
            print("API exited. Picking up the saved request.")
            local.work(database, revision)
        final = local.status(database, revision)
        assert final["state"] == "succeeded"
        assert final["result"]["stockouts"] == 49415
        print("Saved", final["result"]["stockouts"], "stockout months")


if __name__ == "__main__":
    compare(use_callback=True)
    compare(use_callback=False)
