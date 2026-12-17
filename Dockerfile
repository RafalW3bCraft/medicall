FROM python:3.13-slim

WORKDIR /app

# Install uv
COPY --from=ghcr.io/astral-sh/uv:0.12.4 /uv /uvx /bin/

# Copy project files
COPY pyproject.toml README.md LICENSE ./
COPY wadjet_tech/ wadjet_tech/

# Install dependencies
RUN uv pip install --system -e .

EXPOSE 8000
CMD ["uvicorn", "wadjet_tech.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
