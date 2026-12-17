FROM python:3.11-slim

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
        sudo \
        iputils-ping \
        procps \
        iproute2 \
    && rm -rf /var/lib/apt/lists/*

COPY docker/requirements.txt /opt/requirements.txt
RUN pip install --no-cache-dir -q -r /opt/requirements.txt

RUN mkdir -p /opt/app
COPY docker/modbus_engineroom.py /opt/app/modbus_engineroom.py
COPY docker/hmi_app.py /opt/app/hmi_app.py
COPY docker/generate_flags.py /opt/app/generate_flags.py
COPY docker/entrypoint.sh /opt/entrypoint.sh
RUN chmod +x /opt/entrypoint.sh /opt/app/modbus_engineroom.py /opt/app/hmi_app.py

EXPOSE 502 8080

ENTRYPOINT ["/opt/entrypoint.sh"]
