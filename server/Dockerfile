FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg openssl fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
# For the bird classifier. Roost runs without it, but then every visit waits for you to name the bird.
RUN pip install --no-cache-dir "numpy>=2,<3"
WORKDIR /app
COPY server/*.py server/config.yaml /app/
COPY server/camera_files /app/camera_files
COPY server/static /app/static
COPY server/models /app/models
COPY tools/build_roost_fw.py tools/scrub_dev_app.py /app/tools/
ENV ROOST_CONFIG=/app/config.yaml
ENV VICO_CONFIG=/app/config.yaml
ENV ROOST_DATA_DIR=/data
ENV VICO_DATA_DIR=/data
EXPOSE 8787 8788
VOLUME ["/data"]
CMD ["python3", "/app/launch.py"]
