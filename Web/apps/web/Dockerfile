# syntax=docker/dockerfile:1
# Built from the Web/ directory: the editor shares the diagram model with the services, so the build needs the
# workspace, not just this folder.
FROM node:22-alpine AS build
WORKDIR /src
# Manifests first: a change to the source should not reinstall the dependency tree.
COPY package.json package-lock.json ./
COPY apps/web/package.json apps/web/
COPY packages/diagram-core/package.json packages/diagram-core/
COPY services/collab/package.json services/collab/
COPY e2e/package.json e2e/
RUN npm ci
COPY tsconfig.base.json ./
COPY packages/diagram-core packages/diagram-core
COPY apps/web apps/web
RUN npm run build -w @uml/web

FROM nginx:1.30.5-alpine
# The entrypoint of this image renders every template into /etc/nginx/conf.d before nginx starts.
COPY apps/web/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /src/apps/web/dist /usr/share/nginx/html
ENV GATEWAY_ORIGIN=http://gateway:8080
EXPOSE 80
