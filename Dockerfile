FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

WORKDIR /app

# Pinned build tool and base image; runtime dependencies come from uv.lock.
COPY --from=ghcr.io/astral-sh/uv:0.13.13@sha256:9e1c389e8f3a953f5ae331d9ff0bc33740f897ac790c7333a3dc2326606b16fe /uv /bin/

# Copy project files
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY wadjet_tech/ wadjet_tech/

# Install dependencies
RUN uv sync --frozen --no-dev --no-editable

# Keep older start commands usable throughout the rolling deployment.
RUN ln -s wadjet_tech medicall

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN groupadd --gid 1000 render-secrets \
    && useradd --create-home --uid 10001 --groups render-secrets --shell /bin/bash app \
    && install -d -m 0700 -o app -g app /home/app/.ssh
USER app

EXPOSE 8000
CMD ["python", "-m", "wadjet_tech.demo_server"]
