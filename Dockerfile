FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY examples ./examples

RUN pip install --no-cache-dir .

EXPOSE 8765
CMD ["sh", "-c", "driftgraph ui examples/acme-commerce.rl --host 0.0.0.0 --port ${PORT:-8765}"]
