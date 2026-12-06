FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

WORKDIR /opt/sanjaya
RUN pip install --no-cache-dir uv==0.12.17
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev --group services
ENV PATH="/opt/sanjaya/.venv/bin:$PATH"
COPY config ./config
COPY scripts ./scripts
COPY constitution ./constitution
COPY divisions ./divisions
COPY playbooks ./playbooks
COPY workflows ./workflows
COPY sessions ./sessions
COPY ops ./ops
COPY proving ./proving
RUN useradd --create-home --uid 10001 sanjaya \
    && mkdir -p /var/lib/sanjaya/raw /var/lib/sanjaya/dagster \
    && chown -R sanjaya:sanjaya /var/lib/sanjaya /opt/sanjaya/config
USER sanjaya
