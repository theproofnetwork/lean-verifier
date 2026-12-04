# syntax=docker/dockerfile:1
# The Lean verifier's two images (issue #10): `build` compiles and exports, `check` judges
# the exports. Separate, so a new kernel doesn't make what was compiled worthless.
ARG UBUNTU=ubuntu:24.04@sha256:9c7f200c07e3d4a03e7249d2c16bf66a51120fb876aa2242cf31451412543289

FROM ${UBUNTU} AS system
# Links the published images (ghcr.io/theproofnetwork/lean-build, lean-check) to this repository.
LABEL org.opencontainers.image.source=https://github.com/theproofnetwork/lean-verifier
RUN apt-get update && apt-get install -y --no-install-recommends git python3 ca-certificates && rm -rf /var/lib/apt/lists/*

FROM system AS toolchain-inputs
RUN apt-get update && apt-get install -y --no-install-recommends binutils curl file jq \
    && rm -rf /var/lib/apt/lists/*
COPY toolchain/ /toolchain/
RUN python3 /toolchain/scripts/check-toolchain-lock.py /toolchain/toolchain.lock \
    && jq -er .lean.version /toolchain/toolchain.lock >/lean-version

FROM toolchain-inputs AS toolchain
RUN apt-get update && apt-get install -y --no-install-recommends zstd && rm -rf /var/lib/apt/lists/*
RUN /toolchain/scripts/provision-toolchain.sh /toolchain/toolchain.lock /opt/lean \
    && /toolchain/scripts/build-tools.sh /toolchain/toolchain.lock /opt/bin lean \
    && mv /opt/bin/lean4export /opt/lean/bin/lean4export \
    && chmod -R a-w /opt/lean /opt/bin

FROM toolchain-inputs AS kernels
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libffi-dev libgmp-dev libtinfo6 xz-utils && rm -rf /var/lib/apt/lists/*
RUN /toolchain/scripts/build-tools.sh /toolchain/toolchain.lock /opt/bin kernels \
    && chmod -R a-w /opt/bin

FROM toolchain AS tools
ENV PATH=/opt/lean/bin:/usr/bin:/bin
COPY src/build/Plan.lean src/build/lakefile.toml src/build/lake-manifest.json /plan/
RUN cd /plan && lake build plan

# Lean's own axioms and the kernel's built-in constants, with all they stand on, exported from Init
# by this toolchain's lean4export: what a challenge's are compared with (#111). No package code runs here.
FROM toolchain AS init
ENV PATH=/opt/lean/bin:/usr/bin:/bin
RUN echo '{"challenge_module": "Init", "solution_module": "Init", "theorem_names": [], "permitted_axioms": ["propext", "Quot.sound", "Classical.choice"]}' >/init.json \
    && /opt/bin/comparator --print-export-targets /init.json >/init.targets \
    && LEAN_PATH=/opt/lean/lib/lean xargs -a /init.targets lean4export Init -- >/init.export \
    && test -s /init.export

FROM toolchain AS build-toolchain
# Source browsing and editor indexes are unnecessary for compiling or exporting proofs.
# Keep the split oleans and IR for imports, and the native tools and libraries for
# Lake packages with precompiled modules or native targets (including make_export.py).
RUN rm -rf /opt/lean/src/lean \
    && find /opt/lean/lib/lean -type f -name '*.ilean' -delete

FROM system AS build
# zstd and comparator are for `make_export.py`, which provers run on their own machines (proofexchange.org#33); no step uses them.
RUN apt-get update && apt-get install -y --no-install-recommends zstd && rm -rf /var/lib/apt/lists/*
COPY --from=build-toolchain /opt/lean /opt/lean
COPY --from=toolchain /opt/bin/comparator /opt/px/comparator
COPY --from=tools /plan/.lake/build/bin/plan /opt/px/plan
COPY --from=toolchain-inputs /lean-version /opt/px/lean-version
COPY src/px.py src/build/*.py /opt/px/

FROM system AS check
# For `unpack`: uploaded exports are zstd files (proofexchange.org#33).
RUN apt-get update && apt-get install -y --no-install-recommends libgmp10 zstd && rm -rf /var/lib/apt/lists/*
COPY --from=toolchain /opt/bin/comparator /opt/px/comparator
COPY --from=init /init.export /opt/px/init.export
COPY --from=kernels /opt/bin/nanoda_bin /opt/bin/eink0rn /opt/px/
COPY --from=toolchain-inputs /lean-version /opt/px/lean-version
COPY src/px.py src/check/*.py /opt/px/
