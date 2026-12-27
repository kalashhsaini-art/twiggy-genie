FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8001

WORKDIR /app

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /var/lib/twiggy \
    && ln -s /var/lib/twiggy/twiggy.db /app/twiggy.db \
    && chmod +x /app/start.sh

EXPOSE 8001 8003
VOLUME ["/var/lib/twiggy"]

CMD ["/app/start.sh"]
