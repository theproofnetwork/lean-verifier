# syntax=docker/dockerfile:1
# The Lean verifier's two images (issue #10): `build` compiles and exports, `check` judges
# the exports. Separate, so a new kernel doesn't make what was compiled worthless.
ARG UBUNTU=ubuntu:24.04@sha256:9c7f200c07e3d4a03e7249d2c16bf66a51120fb876aa2242cf31451412543289

FROM ${UBUNTU} AS system
# Links the published images (ghcr.io/theproofnetwork/lean-build, lean-check) to this repository.
LABEL org.opencontainers.image.source=https://github.com/theproofnetwork/lean-verifier
RUN apt-get update && apt-get install -y --no-install-recommends git python3 ca-certificates && rm -rf /var/lib/apt/lists/*

FROM system AS toolchain
RUN apt-get update && apt-get install -y --no-install-recommends curl jq zstd
COPY toolchain/toolchain.lock /toolchain.lock
COPY toolchain/scripts/provision-toolchain.sh /provision-toolchain.sh
RUN printf '#!/bin/sh\nexec "$@"\n' >/usr/local/bin/sudo && chmod 0755 /usr/local/bin/sudo && bash /provision-toolchain.sh /toolchain.lock

FROM toolchain AS tools
ENV PATH=/opt/lean/bin:/usr/bin:/bin
COPY src/patches /patches
RUN git clone -q https://github.com/leanprover/comparator /comparator && cd /comparator \
    && git checkout -q 2312244ac716564a61cc0bf4e107d9abf1757a61 && git apply /patches/*.patch && lake build comparator
COPY src/build/Plan.lean src/build/lakefile.toml src/build/lake-manifest.json /plan/
RUN cd /plan && lake build plan

# Lean's own axioms and the kernel's built-in constants, with all they stand on, exported from Init
# by this toolchain's lean4export: what a challenge's are compared with (#111). No package code runs here.
FROM tools AS init
RUN echo '{"challenge_module": "Init", "solution_module": "Init", "theorem_names": [], "permitted_axioms": ["propext", "Quot.sound", "Classical.choice"]}' >/init.json \
    && /comparator/.lake/build/bin/comparator --print-export-targets /init.json >/init.targets \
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
COPY --from=tools /comparator/.lake/build/bin/comparator /opt/px/comparator
COPY --from=tools /plan/.lake/build/bin/plan /opt/px/plan
COPY src/px.py src/build/*.py /opt/px/

FROM system AS check
# For `unpack`: uploaded exports are zstd files (proofexchange.org#33).
RUN apt-get update && apt-get install -y --no-install-recommends zstd && rm -rf /var/lib/apt/lists/*
COPY --from=tools /comparator/.lake/build/bin/comparator /opt/px/comparator
COPY --from=init /init.export /opt/px/init.export
COPY --from=toolchain /opt/bin/nanoda_bin /opt/bin/eink0rn /opt/px/
COPY src/px.py src/check/*.py /opt/px/
