FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN groupadd --system openvence && useradd --system --gid openvence --home-dir /app openvence

COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install --no-cache-dir .

USER openvence

CMD ["python", "-m", "openvence.bot"]
