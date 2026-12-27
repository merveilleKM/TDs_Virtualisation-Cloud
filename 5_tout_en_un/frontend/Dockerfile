FROM nginx:latest

COPY index.html app.js config.js /usr/share/nginx/html/
COPY env.sh /docker-entrypoint.d/40-env.sh
RUN sed -i 's/\r$//' /docker-entrypoint.d/40-env.sh \
    && chmod +x /docker-entrypoint.d/40-env.sh

EXPOSE 80