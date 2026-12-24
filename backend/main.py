from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .config import get_settings, API_V1_PREFIX
from .routes import auth_router, programs_router, workouts_router, users_router, reports_router
from .middleware import TokenAuthMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from typing import Any, cast
from .utils.limiter import limiter

## ENV VARS
client_url = get_settings()
redis_host = client_url.REDIS_HOST
origins = [client_url.CLIENT_URL]

## Setup API
app = FastAPI()

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, cast(Any,_rate_limit_exceeded_handler))

## Middleware
app.add_middleware(TokenAuthMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
    max_age=3600
)

## Routes
api_v1_router = APIRouter(prefix=API_V1_PREFIX)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(programs_router)
api_v1_router.include_router(workouts_router)
api_v1_router.include_router(reports_router)

app.include_router(api_v1_router)

@app.get("/")
async def root():
    return {"message": "Backend hit..."}
