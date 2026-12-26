FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends nginx && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN rm -f /etc/nginx/sites-enabled/default && cp nginx.conf /etc/nginx/conf.d/default.conf && mkdir -p /data
ENV DATABASE_PATH=/data/twiggy.db
EXPOSE 10000
CMD ["sh","./start.sh"]
