# Frontend: build the SPA, serve the static bundle with Nginx.
FROM node:22-alpine AS build

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:1.27-alpine AS serve

COPY --from=build /app/dist /usr/share/nginx/html
# Proxy /api to the FastAPI service inside the Compose network.
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80
