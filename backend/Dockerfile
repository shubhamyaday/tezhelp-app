FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
EXPOSE 8001
# One process: the reminder / vendor / partner / Tez-agent loops run inside it. Never run two copies with BACKGROUND_JOBS on.
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8001"]
