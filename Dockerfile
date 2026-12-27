# syntax=docker/dockerfile:1
# Only the build stages contain a shell or package manager. The runtime images
# contain a static binary, a CA bundle, and numeric-user metadata.
FROM --platform=$BUILDPLATFORM alpine:3.22.2@sha256:4b7ce07002c69e8f3d704a9c5d6fd3053be500b7f1c69fc0d80990c2ad8dd412 AS fetch-tools
RUN apk add --no-cache ca-certificates wget unzip \
    && mkdir -p /out/bin /out/etc /out/hysteria-state \
    && printf 'vpn:x:10001:10001:VPN:/nonexistent:/sbin/nologin\nhysteria:x:10002:10002:Hysteria:/nonexistent:/sbin/nologin\n' > /out/etc/passwd \
    && printf 'vpn:x:10001:\nhysteria:x:10002:\n' > /out/etc/group \
    && chown 10002:10002 /out/hysteria-state \
    && chmod 0700 /out/hysteria-state

# Release artifacts and SHA-256 digests were checked against the official GitHub
# release API. Updates are deliberate edits, never an implicit latest download.
FROM fetch-tools AS fetch-xray
ARG TARGETARCH
RUN set -eu; \
    case "$TARGETARCH" in \
      amd64) asset=Xray-linux-64.zip; digest=e4bd9119f50ae7c41658b1abd0679ae06f98bd864a2907ff33f2f2cf7081b214 ;; \
      arm64) asset=Xray-linux-arm64-v8a.zip; digest=1811c8f1da0c3b6dc707ebaf1c8390e987ba39859a8f0a7aadd8526157f2ec8d ;; \
      *) echo "Unsupported target architecture: $TARGETARCH" >&2; exit 1 ;; \
    esac; \
    wget -q -O /tmp/xray.zip "https://github.com/XTLS/Xray-core/releases/download/v26.10.31/$asset"; \
    printf '%s  %s\n' "$digest" /tmp/xray.zip | sha256sum -c -; \
    unzip -p /tmp/xray.zip xray > /out/bin/xray; \
    chmod 0755 /out/bin/xray

# Build the pinned upstream release with a receive-buffer-only Linux patch.
# The toolchain and repository checkout stay in the disposable build stage.
FROM fetch-tools AS build-hysteria
ARG BUILDARCH
RUN set -eu; apk add --no-cache git python3; \
    case "$BUILDARCH" in \
      amd64) digest=65efbc80fdc1fa2cd2631cad5b481777a68e8725f34e89f50fc6ac714e379b40 ;; \
      arm64) digest=a06e99309dbcbdca1a8ccd2282c3ee146e55930886e26b4f1193269587165f49 ;; \
      *) exit 1 ;; \
    esac; \
    wget -q -O /tmp/go.tgz "https://dl.google.com/go/go1.27.3.linux-$BUILDARCH.tar.gz"; \
    echo "$digest  /tmp/go.tgz" | sha256sum -c -; \
    tar -C /usr/local -xzf /tmp/go.tgz
ENV PATH="/usr/local/go/bin:${PATH}" CGO_ENABLED=0 GOWORK=off GOTOOLCHAIN=local
RUN git clone --depth=1 --branch app/v2.13.0 https://github.com/HyNetworks/hysteria.git /src
COPY server/hysteria/ /patch/
RUN python3 /patch/prepare.py /src && cd /src/core && go test -mod=readonly -v ./receivebudget
ARG TARGETARCH
RUN cd /src/app && GOARCH="$TARGETARCH" go build -mod=readonly -trimpath -buildvcs=false -ldflags='-s -w' -o /out/bin/hysteria .

FROM scratch AS runtime
COPY --from=fetch-tools /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
COPY --from=fetch-tools /out/etc/ /etc/
USER 10001:10001
WORKDIR /

FROM runtime AS xray
LABEL org.opencontainers.image.title="Personal VPN - Xray" \
      org.opencontainers.image.version="26.10.31" \
      org.opencontainers.image.source="https://github.com/XTLS/Xray-core"
COPY --from=fetch-xray /out/bin/xray /usr/local/bin/xray
EXPOSE 443/tcp
ENTRYPOINT ["/usr/local/bin/xray"]
CMD ["run", "-config", "/etc/vpn/xray.json"]

FROM runtime AS hysteria
USER 10002:10002
LABEL org.opencontainers.image.title="Personal VPN - Hysteria 2" \
      org.opencontainers.image.version="2.13.0-pvn384" \
      org.opencontainers.image.source="https://github.com/HyNetworks/hysteria"
COPY --from=build-hysteria /out/bin/hysteria /usr/local/bin/hysteria
# Docker initializes a fresh named volume from this owned image directory.
# Keep this path consistent with acme.dir in the generated configuration.
COPY --from=fetch-tools --chown=10002:10002 /out/hysteria-state/ /var/lib/hysteria/
EXPOSE 443/udp 80/tcp
ENTRYPOINT ["/usr/local/bin/hysteria"]
CMD ["server", "-c", "/etc/vpn/hysteria.json"]
