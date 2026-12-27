FROM alpine:latest

WORKDIR /app

RUN apk add --no-cache python3 py3-pip \
    && pip3 install --no-cache-dir --break-system-packages flask flask-cors

COPY server.py .

ENV FLASK_APP=server.py
EXPOSE 5000

CMD ["flask", "run", "--host=0.0.0.0", "--port=5000"]