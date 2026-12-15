FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MP_DATA_DIR=/var/lib/mp-capital-intelligence

WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --disable-pip-version-check -r requirements.txt \
    && groupadd --system mpapp \
    && useradd --system --gid mpapp --home-dir /app mpapp \
    && mkdir -p /var/lib/mp-capital-intelligence \
    && chown mpapp:mpapp /var/lib/mp-capital-intelligence

COPY app ./app
COPY samples ./samples
COPY scripts ./scripts

USER mpapp
VOLUME ["/var/lib/mp-capital-intelligence"]
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
