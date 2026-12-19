#!/usr/bin/with-contenv bashio
# shellcheck shell=bash
set -e

listen="127.0.0.1"
if bashio::config.true 'expose_lan'; then
    listen="0.0.0.0"
fi
level="$(bashio::config 'log_level')"
args=(config -out /data/go2rtc.yaml -rtsp "${listen}:8655" -api "127.0.0.1:11984" -log-level "${level}")
if bashio::config.true 'hardware'; then
    args+=(-hardware)
fi

# Lee las cuentas de la integración "Xiaomi Cloud Camera" y genera la configuración de go2rtc.
until xmstreamer "${args[@]}"; do
    bashio::log.warning "No se pudo leer la integración Xiaomi Cloud Camera; reintento en 60 s"
    sleep 60
done

bashio::log.info "RTSP en rtsp://${listen}:8655/<did> (SD) y /<did>_hd (HD)"
exec go2rtc -config /data/go2rtc.yaml
