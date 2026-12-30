# tarekeep runs as one small process with one file behind it.
#
#   docker build -t tarekeep .
#   docker run --rm -v "$PWD/data:/data" tarekeep --db /data/pool.sqlite db status
#
# The ledger lives on a mounted volume; nothing is baked into the image.

FROM python:3.12-slim AS build
WORKDIR /src
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir uv \
    && uv build --wheel --out-dir /dist

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TAREKEEP_DB=/data/tarekeep.sqlite
RUN groupadd --system tarekeep && useradd --system --gid tarekeep --home /data tarekeep \
    && mkdir -p /data && chown tarekeep:tarekeep /data
COPY --from=build /dist/*.whl /tmp/
RUN pip install --no-cache-dir /tmp/*.whl && rm -f /tmp/*.whl
USER tarekeep
VOLUME ["/data"]
# The health command exits non-zero when the ledger is at the wrong schema or
# inconsistent with itself, so Docker restarts a container it cannot trust.
HEALTHCHECK --interval=60s --timeout=5s --retries=3 CMD ["tarekeep", "db", "healthcheck"]
ENTRYPOINT ["tarekeep"]
CMD ["db", "status"]
