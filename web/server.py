"""Loopback only. One serialized worker owns the SQLite connection and LangGraph run."""

import asyncio
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from inference.local import Provider
from memory import Store

from . import StaleView, Workspace


def create_app(path: Path, provider: Provider | None, port: int = 8765):
    @asynccontextmanager
    async def lifespan(app):
        loop = asyncio.get_running_loop()
        with ThreadPoolExecutor(max_workers=1) as worker:
            store = await loop.run_in_executor(worker, Store, path)
            try:
                yield {"workspace": Workspace(store, provider), "worker": worker}
            finally:
                await loop.run_in_executor(worker, store.db.close)

    async def command(request: Request):
        host = request.headers.get("host")
        if (
            host not in {f"127.0.0.1:{port}", f"localhost:{port}"}
            or request.headers.get("origin") != f"http://{host}"
            or request.headers.get("content-type") != "application/json"
            or request.headers.get("x-workspace") != "local"
        ):
            return JSONResponse(
                {"error": "Open the local workspace directly."}, status_code=403
            )
        try:
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > 32000:
                    raise ValueError("Quote too long")
                body.extend(chunk)
            data = json.loads(body)
            if not isinstance(data, dict):
                raise TypeError("Expected a workspace command")
            state = await asyncio.get_running_loop().run_in_executor(
                request.state.worker, request.state.workspace.dispatch, data
            )
            return JSONResponse(state, headers={"Cache-Control": "no-store"})
        except StaleView as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
        except ValidationError as exc:
            issue = exc.errors(include_input=False, include_url=False)[0]
            return JSONResponse(
                {
                    "error": f"Check {' '.join(map(str, issue['loc'])) or 'quote'}: {issue['msg']}"
                },
                status_code=422,
            )
        except (
            KeyError,
            TypeError,
            AttributeError,
            OverflowError,
            RecursionError,
            UnicodeError,
            json.JSONDecodeError,
        ):
            return JSONResponse(
                {"error": "Check the request fields and try again."}, status_code=400
            )
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        except sqlite3.Error:
            return JSONResponse(
                {
                    "error": "Database busy or unavailable. Reopen the workspace before retrying."
                },
                status_code=503,
            )

    files = StaticFiles(directory=Path(__file__).with_name("static"), html=True)
    return Starlette(
        routes=[Route("/work", command, methods=["POST"]), Mount("/", app=files)],
        lifespan=lifespan,
    )
