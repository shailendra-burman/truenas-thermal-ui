FROM python:3.12-slim-bookworm
WORKDIR /app
COPY thermal.py hardware.py collect_hwmon.py fan_inventory.py /app/
COPY web /app/web
USER 65532:65532
EXPOSE 8099
ENTRYPOINT ["python", "-B", "-u", "/app/thermal.py", "--host", "0.0.0.0", "--port", "8099", "--config", "/config/config.json"]
