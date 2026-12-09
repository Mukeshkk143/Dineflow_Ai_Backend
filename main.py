from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from config.env import settings
from db.database import init_db
from routes.auth_routes import router as auth_router
from routes.chat_routes import router as chat_router
from routes.notification_routes import router as notification_router
from routes.order_routes import router as order_router
from routes.ws_routes import router as ws_router
from utils.rate_limiter import get_client_ip, rate_limiter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title=settings.APP_TITLE, lifespan=lifespan)


# @app.middleware("http")
# async def token_bucket_rate_limit_middleware(request: Request, call_next):
#     if request.method == "OPTIONS":
#         return await call_next(request)

#     client_ip = get_client_ip(request)
#     allowed, remaining, retry_after = rate_limiter.allow_request(client_ip)

#     if not allowed:
#         return JSONResponse(
#             status_code=429,
#             content={
#                 "detail": f"Rate limit exceeded. A new request token is added every {int(rate_limiter.refill_seconds)} seconds.",
#                 "retry_after_seconds": retry_after,
#             },
#             headers={
#                 "Retry-After": str(retry_after),
#                 "X-RateLimit-Limit": str(rate_limiter.capacity),
#                 "X-RateLimit-Remaining": "0",
#             },
#         )

#     response = await call_next(request)
#     response.headers["X-RateLimit-Limit"] = str(rate_limiter.capacity)
#     response.headers["X-RateLimit-Remaining"] = str(remaining)
#     return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(order_router)
app.include_router(notification_router)
app.include_router(ws_router)


@app.get("/")
def home():
    return {"message": "DineFlow AI Server is running"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=False)
