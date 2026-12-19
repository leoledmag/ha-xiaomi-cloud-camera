ARG BUILD_FROM=ghcr.io/home-assistant/amd64-base:3.21

# 1) Programa xmstreamer (Go), compilado desde el repositorio.
FROM golang:1.26-alpine AS build
ARG STREAMER_REF=main
RUN apk add --no-cache git
RUN git clone --depth 1 --branch "${STREAMER_REF}" \
        https://github.com/leoledmag/ha-xiaomi-cloud-camera.git /src
WORKDIR /src/streamer
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/xmstreamer ./cmd/xmstreamer

# 2) Imagen del complemento: go2rtc + ffmpeg (conversión a H.264 + AAC).
FROM ${BUILD_FROM}
ARG BUILD_ARCH=amd64
ARG GO2RTC_VERSION=1.10.0
RUN apk add --no-cache ffmpeg \
    && case "${BUILD_ARCH}" in \
         amd64) GOARCH=amd64 ;; \
         aarch64) GOARCH=arm64 ;; \
         *) echo "arquitectura no soportada: ${BUILD_ARCH}" >&2; exit 1 ;; \
       esac \
    && curl -fsSL -o /usr/local/bin/go2rtc \
        "https://github.com/AlexxIT/go2rtc/releases/download/v${GO2RTC_VERSION}/go2rtc_linux_${GOARCH}" \
    && chmod +x /usr/local/bin/go2rtc
COPY --from=build /out/xmstreamer /usr/local/bin/xmstreamer
COPY run.sh /run.sh
RUN chmod +x /run.sh
CMD ["/run.sh"]
