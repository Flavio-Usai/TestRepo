FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY inbox_bot ./inbox_bot
RUN useradd --create-home bot
USER bot
CMD ["python", "-m", "inbox_bot.main"]
