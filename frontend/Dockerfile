FROM node:22-slim AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# These values are compiled into the build, so they are build arguments.
ARG API_INTERNAL_URL=http://api:8000
ARG NEXT_PUBLIC_BASEMAP_STYLE_URL=https://tiles.openfreemap.org/styles/positron
ARG NEXT_PUBLIC_DEFAULT_COUNTY=24510
ENV API_INTERNAL_URL=$API_INTERNAL_URL \
    NEXT_PUBLIC_BASEMAP_STYLE_URL=$NEXT_PUBLIC_BASEMAP_STYLE_URL \
    NEXT_PUBLIC_DEFAULT_COUNTY=$NEXT_PUBLIC_DEFAULT_COUNTY
RUN npm run build

FROM node:22-slim
WORKDIR /app
ENV NODE_ENV=production
COPY --from=build /app ./
USER node
EXPOSE 3000
CMD ["npm", "run", "start"]
