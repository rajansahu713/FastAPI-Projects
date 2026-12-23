# Why did my FastAPI test wait for a background task?

Both runs of [compare.py](compare.py) return HTTP 202 with a body that says `pending`. In one of them, by the time the test gets that response, the calculation has already finished.

## Run the comparison

Use Python 3.11+ with SQLite, uv, `shasum` and Bash or Zsh. Copy `compare.py` to a fresh private directory. Review the [forecast code](https://github.com/primitivesystemsdev/examples/blob/db3a27deae01b0d5a84c44f75953ffe00c5deb88/python/first_worker/local.py) and download the [demo wheel](https://github.com/primitivesystemsdev/examples/releases/download/python-worker-db3a27de/primitive_fastapi_forecast_demo-0.0.0-py3-none-any.whl) into the same directory.

The `first_worker.local` module from Primitive Systems’ example wheel simulates 100,000 months of demand for a shop with 300 units in stock. It saves the request and result in SQLite. No server port, broker or account is needed. Run this from that directory. uv can download the dependencies.

```sh
wheel=primitive_fastapi_forecast_demo-0.0.0-py3-none-any.whl
printf '%s  %s\n' 'c4546ccfcb13d163fe56141fc0017ef5c3bf761082884775e7db217ca7f622fe' "$wheel" |
  shasum -a 256 -c - &&
  env -u PYTHONPATH -u PYTHONHOME uv run --no-project --isolated \
    --with "./$wheel" --with httpx==0.29.0 --with starlette==1.11.2 python -I compare.py
```

The script runs both forecasts and prints

```text
BackgroundTasks
POST 202 pending -> GET 200 succeeded
Saved 49415 stockout months
Separate worker
POST 202 pending -> GET 200 pending
API exited. Picking up the saved request.
Saved 49415 stockout months
```

## What changed?

- **BackgroundTasks.** FastAPI schedules a calculation in the API process. [Starlette sends the response body first](https://github.com/Kludex/starlette/blob/1.11.2/starlette/responses.py#L167-L175), then awaits the callback. [HTTPX's in-process ASGI transport](https://github.com/encode/httpx/blob/0.29.0/httpx/_transports/asgi.py#L169-L187) waits for the app to return. A network client could receive the body earlier.
- **Separate worker.** The POST saves the request without starting the calculation. GET follows `Location` and still finds it pending. The parent process waits for the API process to exit, then picks up that exact revision from SQLite.

Both runs save the request. The difference is which process does the work. Each run deletes its temporary database on exit.

This example has one synthetic shop and no authentication. Before exposing a route, authorize each read and approval, keep the database on persistent storage and decide how the worker will restart. For workers on several machines, see [Celery in FastAPI](../Celery%20in%20FastAPI/README.md).
