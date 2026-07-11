FROM python:3.12-alpine

WORKDIR /app

# httpx is the only dependency — no framework needed
RUN pip install --no-cache-dir httpx==0.27.*

COPY main.py .

# Default buffer location — mount a volume here in production
RUN mkdir -p /buffer

ENV KSHETRA_SOCKET=/tmp/kshetra.sock \
    KSHETRA_BUFFER_DB=/buffer/events.db \
    KSHETRA_FLUSH_INTERVAL=5 \
    KSHETRA_BATCH_SIZE=50

# Run unbuffered so logs appear immediately
CMD ["python", "-u", "main.py"]
