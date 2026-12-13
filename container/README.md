# Worker containers

Base worker image (Kali tooling; built from this directory):

```
docker build . -t theprawnresearch-worker-container
```

Derived image with all agent CLIs installed (built from the repo root):

```
docker build -f container/Dockerfile.oauth -t theprawnresearch-worker-oauth:latest .
```

Images are built locally. GHCR publishing is manual/opt-in only (large images,
metered registry storage) — see `.github/workflows/build-container-ghcr.yml`.
The upstream base this derives from is `ghcr.io/oritera/cairn-worker-container`.
