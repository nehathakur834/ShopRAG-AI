"""Aggregate all HTTP routers."""

from fastapi import APIRouter

from app.api.routes import (
    admin,
    auth,
    chat,
    orders,
    policies,
    products,
    realtime,
    returns,
    support,
    webhooks,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(orders.router)
api_router.include_router(products.router)
api_router.include_router(policies.router)
api_router.include_router(returns.router)
api_router.include_router(chat.router)
api_router.include_router(support.router)
api_router.include_router(admin.router)
api_router.include_router(webhooks.router)
api_router.include_router(realtime.router)
