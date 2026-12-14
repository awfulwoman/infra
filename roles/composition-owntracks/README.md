# OwnTracks

[OwnTracks](https://owntracks.org) is a self-hosted location tracking system. Mobile apps for iOS and Android publish GPS location updates over MQTT. This composition provides the recorder, which stores and serves the data, and a web frontend to view location history on a map.

The recorder subscribes to `owntracks/#` on the `composition-mqtt` broker. Its configuration comes from the env file: `OTR_HOST=mosquitto`, the broker's container name on `{{ default_docker_network }}`, so the connection never leaves the host. Location history is stored persistently in `{{ composition_config }}/store`.

## Services

| Service | Port | Purpose |
|---------|------|---------|
| `owntracks-recorder` | `127.0.0.1:8083` | HTTP API + data storage |
| `owntracks-frontend` | `127.0.0.1:9754` | Map web UI |

Both are exposed via Traefik at `owntracks-recorder.<domain>` and `owntracks.<domain>` respectively.

## Volumes

| Path | Purpose |
|------|---------|
| `{{ composition_config }}/store` | Location history data |
| `{{ composition_config }}/config` | Mounted at `/config` in both containers |

`templates/recorder.conf.j2` writes `recorder.conf` to `{{ composition_config }}/recorder.conf` — one level above the mounted `/config` directory, so the file does not reach the container. The recorder runs entirely on its env-file settings; the templated `mqtt.<domain>` host in it is not what the service uses.

## Integration

- **MQTT**: The recorder connects to the `composition-mqtt` broker by container name (`mosquitto`), on the shared Docker network.
- **Home Assistant**: HA has a native OwnTracks integration that can also subscribe to the same MQTT topics.

## DNS

Registers subdomains: `owntracks-recorder`, `owntracks`
