# image of the parser in queue mode, used by the C# service in docker compose
FROM python:3.10-slim

# logs show up right away and python does not try to write bytecode in a folder it cannot write
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# requirements first, so changing the code does not install everything again
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY parser ./parser

# the parser only reads, so it runs as a user that owns nothing
RUN useradd --system --uid 10001 --no-create-home parser
USER parser

# RABBITMQ_URL comes from the environment
CMD ["python", "-m", "parser.worker"]
