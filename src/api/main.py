from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse

from src.api.routes import router
from src.db.database import init_db
from src.utils.logger import get_logger

log = get_logger("api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()  # create the tables on first start
    yield


app = FastAPI(
    title="Multi-Agent Code Generator",
    description=(
        "Natural language to tested code in several languages, using a team of agents "
        "(analyzer, generator, reviewer, tester, debugger, explainer) and a Docker sandbox."
    ),
    version="1.0.0",
    lifespan=lifespan,
)
app.include_router(router)



@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse(url="/docs")

@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    log.exception("unhandled error on %s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error. See the server log for details."},
    )