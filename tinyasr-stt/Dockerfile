# syntax=docker/dockerfile:1
ARG BUILD_FROM=debian:bookworm-slim

# TinyASR source (vendored under vendor/, upstream commit in vendor/UPSTREAM_COMMIT)
FROM rust:1-bookworm AS build
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY vendor/ /src/
RUN cargo build --release --features c-api
COPY cli.c /src/cli.c
RUN mkdir -p /out \
    && gcc -O2 -Iinclude cli.c target/release/libtinyasr.a -o /out/tinyasr-cli -lpthread -lm -ldl

FROM ${BUILD_FROM}
ENV LANG=C.UTF-8 \
    PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN mkdir -p /opt/tinyasr /app /data/models
COPY --from=build /out/tinyasr-cli /opt/tinyasr/tinyasr-cli
COPY server.py /app/server.py
WORKDIR /app
CMD ["python3", "/app/server.py"]
