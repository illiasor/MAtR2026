FROM python:3.12-slim AS builder
WORKDIR /build
COPY requirements.txt ./
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/srv
WORKDIR /srv
COPY --from=builder /install /usr/local
COPY requirements.txt ./
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
RUN useradd -r -u 10002 sunsub && chown -R sunsub /srv
USER sunsub
EXPOSE 8002
HEALTHCHECK --interval=15s --timeout=3s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8002/health')"
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8002"]
