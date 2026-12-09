FROM golang:1.22 AS build
WORKDIR /src
COPY go.mod ./
COPY serve ./serve
COPY cmd ./cmd
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/gateway ./cmd/gateway

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/gateway /gateway
USER nonroot
EXPOSE 8080
ENTRYPOINT ["/gateway"]
