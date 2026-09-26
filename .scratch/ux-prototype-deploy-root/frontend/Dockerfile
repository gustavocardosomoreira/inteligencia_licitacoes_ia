# Stage 1: Build the Vite app
FROM node:22-alpine AS builder

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .

# VITE_API_URL defaults to /api (relative path proxied by Nginx)
ARG VITE_API_URL=/api
ENV VITE_API_URL=$VITE_API_URL

RUN npm run build

# Stage 2: Serve with Nginx
FROM nginx:alpine

# Install envsubst (gettext)
RUN apk add --no-cache gettext

# Copy the Nginx config template
COPY nginx.conf.template /etc/nginx/nginx.conf.template

# Copy built assets from builder stage
COPY --from=builder /app/dist /usr/share/nginx/html

# Create entrypoint that templates nginx.conf and starts Nginx
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

USER nginx

EXPOSE 8080

CMD ["/entrypoint.sh"]
