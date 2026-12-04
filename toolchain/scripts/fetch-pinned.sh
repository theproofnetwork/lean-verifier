# Sourced by the image build scripts.
fetch_pinned() {
    local url="$1" sha="$2" dest="$3"
    if ! [[ "$sha" =~ ^[a-f0-9]{64}$ ]]; then
        echo "Error: malformed sha256 for $url in lockfile" >&2
        return 1
    fi
    curl --proto '=https' --proto-redir '=https' --tlsv1.2 \
        --fail --silent --show-error --location -o "$dest" -- "$url" || return
    printf '%s  %s\n' "$sha" "$dest" | sha256sum -c --quiet -
}
