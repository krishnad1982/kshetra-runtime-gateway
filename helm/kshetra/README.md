# Kshetra Helm Chart

Deploys the Kshetra Runtime Gateway backend and optional collector sidecar to a Kubernetes cluster (tested on AKS).

## Prerequisites

- Helm 3.x
- An external PostgreSQL instance (Azure Database for PostgreSQL recommended)
- An external Redis instance (Azure Cache for Redis recommended)

## Install

```bash
helm install kshetra ./helm/kshetra \
  --set postgres.dsn="postgresql://user:pass@host:5432/kshetra" \
  --set redis.url="redis://host:6379" \
  --set secrets.jwtSecret="$(openssl rand -hex 32)"
```

## Upgrade

```bash
helm upgrade kshetra ./helm/kshetra --reuse-values
```

## Enable ingress

```bash
helm upgrade kshetra ./helm/kshetra \
  --set ingress.enabled=true \
  --set ingress.host=kshetra.example.com \
  --set ingress.tls=true
```

## Disable collector sidecar

```bash
helm upgrade kshetra ./helm/kshetra --set collector.enabled=false
```

## Values reference

| Key | Default | Description |
|---|---|---|
| `backend.replicas` | `2` | Backend pod count |
| `backend.image` | `kshetra/runtime-gateway:latest` | Backend container image |
| `collector.enabled` | `true` | Deploy the event collector |
| `collector.image` | `kshetra/collector:latest` | Collector container image |
| `collector.flushInterval` | `5` | Seconds between WAL flushes |
| `ingress.enabled` | `false` | Create an Ingress resource |
| `postgres.dsn` | `""` | PostgreSQL connection string |
| `redis.url` | `""` | Redis connection URL |
| `secrets.jwtSecret` | `""` | JWT signing secret |
