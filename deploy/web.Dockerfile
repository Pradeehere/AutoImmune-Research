ARG NODE_IMAGE
ARG WEB_IMAGE
FROM ${NODE_IMAGE} AS assets
WORKDIR /workspace
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ .
RUN npm run build
FROM ${WEB_IMAGE}
COPY --from=assets /workspace/dist/ /usr/share/nginx/html/
COPY deploy/nginx/http.conf /etc/nginx/conf.d/00-http.conf
COPY deploy/nginx/site.conf /etc/nginx/autoimmune/site.conf
COPY deploy/web.conf /etc/nginx/conf.d/default.conf
USER 101:101
