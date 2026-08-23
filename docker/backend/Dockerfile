FROM --platform=linux/arm64 node:24.18.0-alpine AS frontend-build
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build && npx vite build

FROM golang:1.26.5-alpine AS build
WORKDIR /src/backend
COPY backend/go.mod backend/go.sum ./
RUN go mod download
COPY backend/ ./
RUN CGO_ENABLED=0 go build -trimpath -o /out/topic2html-server ./cmd/server && \
	CGO_ENABLED=0 go build -trimpath -o /out/topic2html-migrate ./cmd/migrate

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/topic2html-server /topic2html-server
COPY --from=build /out/topic2html-migrate /topic2html-migrate
COPY --from=frontend-build /src/frontend/dist /srv/topic2html/admin
USER nonroot:nonroot
ENTRYPOINT ["/topic2html-server"]
