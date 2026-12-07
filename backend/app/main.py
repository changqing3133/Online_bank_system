# -*- coding: utf-8 -*-
"""
模块名称: main.py
模块功能: FastAPI 应用入口。负责启动时初始化数据库表结构与演示数据、
          注册认证/储户/管理员路由，并托管前端静态页面。
启动方式: 在 backend 目录下执行  uvicorn app.main:app --reload --port 8000
"""

from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator, Dict

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import FRONTEND_DIR, settings
from app.core.database import init_database_schema
from app.routers import admin, auth, customer
from app.services.seed_service import seed_initial_data


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncGenerator[None, None]:
    """
    应用生命周期钩子：启动时建表并灌入初始数据。

    Args:
        application: FastAPI 应用实例。

    Returns:
        AsyncGenerator[None, None]: 生命周期上下文生成器。
    """
    # 幂等建表与数据初始化
    init_database_schema()
    seed_initial_data()
    yield


# FastAPI 应用实例
app: FastAPI = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="算法与数据结构设计课程设计——网上银行仿真系统 RESTful API",
    lifespan=lifespan,
)

# 允许跨域访问（便于前后端分离调试）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册业务路由
app.include_router(auth.router)
app.include_router(customer.router)
app.include_router(admin.router)


@app.get("/api/health", tags=["系统"], summary="健康检查")
def health_check() -> Dict[str, Any]:
    """
    健康检查接口，返回系统名称、版本与数据库类型。

    Args:
        无

    Returns:
        Dict[str, Any]: 系统状态信息。
    """
    return {"status": "ok", "app": settings.APP_NAME, "version": settings.APP_VERSION, "db": settings.DB_TYPE}


# 托管前端静态资源（若前端目录存在）
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def serve_index() -> FileResponse:
        """
        返回前端单页应用入口页面。

        Args:
            无

        Returns:
            FileResponse: index.html 文件响应。
        """
        return FileResponse(str(FRONTEND_DIR / "index.html"))
