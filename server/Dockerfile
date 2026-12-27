FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg \
        squashfs-tools \
        zip \
        unzip \
        ca-certificates \
        openssl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY server/server.py server/native_features.py server/unsubscribird.py \
     server/bird_id.py server/db.py server/birds_api.py server/ha_api.py \
     server/ota.py server/fw_validate.py server/ota_pb.py server/fw_builder.py \
     server/config.yaml /app/
COPY server/static /app/static
COPY tools /app/tools
COPY firmware/overlay /app/firmware/overlay
ENV ROOST_CONFIG=/app/config.yaml
ENV VICO_CONFIG=/app/config.yaml
ENV ROOST_DATA_DIR=/data
ENV VICO_DATA_DIR=/data
ENV ROOST_REPO=/app
EXPOSE 8787
VOLUME ["/data"]
CMD ["python3", "/app/server.py"]
