FROM ghcr.io/astral-sh/uv:0.14.0 AS uv
FROM python:3.14-slim-bookworm
LABEL org.opencontainers.image.title="PyFleet" \
      org.opencontainers.image.description="Self-hosted dashboard for managing Python bots and services with real-time logs, encrypted secrets, and Playwright support. Deploy with Docker or Proxmox OCI." \
      org.opencontainers.image.licenses="AGPL-3.0-only"
ENV BIND=0.0.0.0 DATA_DIR=/data VAULT_DIR=/vault PYTHONDONTWRITEBYTECODE=1 \
    PYFLEET_PYTHON_312=/usr/local/bin/python3.12 PYFLEET_RUNTIME=bookworm-v1
WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
ARG EXTRA_APT_PACKAGES=""
RUN set -eu; \
    export UV_PYTHON_INSTALL_DIR=/opt/pythons; \
    uv python install 3.12 --no-bin; \
    ln -s "$(uv python find --managed-python 3.12)" /usr/local/bin/python3.12; \
    python3.12 --version; \
    apt-get update; \
    apt-get install -y --no-install-recommends openssl util-linux libatomic1 chromium chromium-driver ffmpeg ${EXTRA_APT_PACKAGES}; \
    python -m venv /tmp/pw; \
    /tmp/pw/bin/pip install --no-cache-dir 'playwright>=1.50,<2'; \
    /tmp/pw/bin/python -m playwright install-deps chromium; \
    rm -rf /tmp/pw /var/lib/apt/lists/*; \
    uv cache clean; \
    useradd --create-home --uid 10001 --user-group fleet; \
    mkdir /data /vault; chown fleet:fleet /data /vault
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY src/*.py ./
COPY src/web ./web
USER 10001:10001
RUN python3.12 -m venv --without-pip /tmp/check && /tmp/check/bin/python --version && rm -rf /tmp/check \
    && chromium --version && chromedriver --version && ffmpeg -version
VOLUME ["/data", "/vault"]
EXPOSE 8080
USER 0:0
ENV HOME=/home/fleet USER=fleet LOGNAME=fleet
CMD ["/usr/bin/setpriv", "--no-new-privs", "/usr/local/bin/python", "-I", "/app/broker.py", "--docker"]
