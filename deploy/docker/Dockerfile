# Optional: the MCP server as a non-root container. The primary deploy is deploy/alpine/ (OpenRC).
#   docker build -f deploy/docker/Dockerfile -t mcp-server-sofabaton .
#   docker run --rm mcp-server-sofabaton doctor      # with the same -e SOFABATON_* settings as below
#   docker run -d --name sofabaton -p 127.0.0.1:8714:8714 -v sofabaton-data:/data -e MCP_HTTP_BIND=0.0.0.0 \
#     -e SOFABATON_URL=http://<sofabaton-x-server>:8480 -e CF_ACCESS_TEAM_DOMAIN=... -e CF_ACCESS_AUD=... \
#     mcp-server-sofabaton
# Binding 0.0.0.0 inside the container requires the Cloudflare Access settings (remote.py refuses otherwise).
# Network: outbound TCP to sofabaton-x-server (SOFABATON_URL) and/or the X2's MQTT broker (SOFABATON_MQTT_URL).
# There is no discovery; the hub and broker addresses are settings. Keep the broker password out of the
# environment: mount a file and set SOFABATON_MQTT_PASSWORD_FILE. `find_remote` without a server (SOFABATON_HUB_IP)
# has the hub connect back to this machine on SOFABATON_DIRECT_PORT (8200): that needs --network host, since
# the address the hub is told to dial is the container's own, which the LAN cannot reach.
FROM python:3.12-alpine AS builder
RUN apk add --no-cache build-base linux-headers
WORKDIR /build
COPY . .
RUN pip wheel --no-cache-dir --wheel-dir=/wheels .

FROM python:3.12-alpine
RUN addgroup -S mcp && adduser -S -G mcp -u 10001 mcp \
    && mkdir /data && chown mcp:mcp /data
COPY --from=builder /wheels /wheels
RUN pip install --no-cache-dir /wheels/*.whl && rm -rf /wheels
USER 10001
WORKDIR /home/mcp
# The state directory: feedback.jsonl, when SOFABATON_FEEDBACK=on. The server keeps nothing else on disk.
ENV SOFABATON_STATE_DIR=/data
VOLUME /data
EXPOSE 8714
# 200 while the hub is reachable (through the server or MQTT), 503 while it is not.
HEALTHCHECK --interval=30s --timeout=3s CMD wget -qO- http://127.0.0.1:8714/healthz || exit 1
ENTRYPOINT ["mcp-server-sofabaton"]
CMD ["serve", "--http"]
