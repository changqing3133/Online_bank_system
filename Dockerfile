# ============================================================
# 网上银行仿真系统 - FastAPI 后端与前端静态托管镜像
# ============================================================
FROM python:3.12-slim

# 设置工作目录与无缓冲输出
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend

# 安装系统基础工具（用于容器健康检查）
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# 安装 Python 依赖
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

# 拷贝后端业务代码与前端静态页面
COPY backend /app/backend
COPY frontend /app/frontend

# 创建密文凭证与数据持久化目录
RUN mkdir -p /app/backend/data

# 暴露 FastAPI 服务端口
EXPOSE 8000

# 启动 Uvicorn 服务器
WORKDIR /app/backend
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
