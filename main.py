import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from database import run_safe_schema_migrations
from ussd import router as ussd_router
from bus_worker import start_bus_deadline_loop


@asynccontextmanager
async def lifespan(app: FastAPI):
    run_safe_schema_migrations()
    worker_task = asyncio.create_task(start_bus_deadline_loop())
    yield
    worker_task.cancel()


app = FastAPI(lifespan=lifespan)
app.include_router(ussd_router)
