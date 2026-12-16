FROM alpine:3.21

ARG SING_BOX_VERSION=1.14.9
ARG TARGETARCH=amd64

RUN apk add --no-cache ca-certificates caddy python3 curl tar nodejs npm \
 && curl -fsSL "https://github.com/SagerNet/sing-box/releases/download/v${SING_BOX_VERSION}/sing-box-${SING_BOX_VERSION}-linux-${TARGETARCH}-musl.tar.gz" \
      | tar -xz -C /tmp \
 && mv "/tmp/sing-box-${SING_BOX_VERSION}-linux-${TARGETARCH}-musl/sing-box" /usr/local/bin/sing-box \
 && chmod +x /usr/local/bin/sing-box \
 && rm -rf /tmp/sing-box-* \
 && sing-box version

COPY entrypoint.py /app/entrypoint.py
COPY relay-entry /app/relay-entry
RUN cd /app/relay-entry && npm install --omit=dev --no-audit --no-fund
WORKDIR /app

ENV PORT=8080 WS_PATH=/ws-r64jp
EXPOSE 8080

CMD ["python3", "/app/entrypoint.py"]
