# syntax=docker/dockerfile:1
# Built from the Web/ directory: this service shares the diagram model with the editor, so the build needs the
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
COPY packages/diagram-core packages/diagram-core
COPY services/collab services/collab
RUN npm run build -w @uml/collab

FROM node:22-alpine
RUN addgroup -S app && adduser -S -G app app
WORKDIR /app
# The bundle carries its dependencies, so there is no node_modules to copy. `migrations` sits next to `dist` exactly
# as it does in the repository, because the migration runner looks for it one level up from the code.
COPY --from=build /src/services/collab/dist ./dist
COPY --from=build /src/services/collab/migrations ./migrations
USER app
ENV NODE_ENV=production
EXPOSE 1234
CMD ["node", "dist/server.js"]
