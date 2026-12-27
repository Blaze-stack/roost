FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY server.py native_features.py unsubscribird.py bird_id.py db.py birds_api.py ha_api.py live.py camera.py config.yaml /app/
COPY camera_files /app/camera_files
COPY static /app/static
ENV ROOST_CONFIG=/app/config.yaml
ENV VICO_CONFIG=/app/config.yaml
ENV ROOST_DATA_DIR=/data
ENV VICO_DATA_DIR=/data
EXPOSE 8787
VOLUME ["/data"]
CMD ["python3", "/app/server.py"]
