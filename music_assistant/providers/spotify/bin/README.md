# librespot binaries

This directory may hold prebuilt `go-librespot` binaries, named
`librespot-<system>-<arch>` (e.g. `librespot-linux-x86_64`,
`librespot-linux-aarch64`, `librespot-macos-arm64`).

The Spotify provider's `get_librespot_binary()` helper (in
`../helpers.py`) **prefers a system-installed binary on `PATH`** — the
Debian `go-librespot` package ships `/usr/bin/go-librespot` — and only
falls back to a bundled binary placed here when no system binary is
found. Bundling is therefore optional.

## Building from source

The binaries are builds of [go-librespot](https://github.com/devgianlu/go-librespot)
(the reverse-engineered Spotify Connect client written in Go). From a
checkout of that repository:

```bash
# native build (Linux x86_64 example)
CGO_ENABLED=1 go build -trimpath \
  -ldflags="-s -w -X github.com/devgianlu/go-librespot.version=v0.9.1" \
  -o librespot-linux-x86_64 ./cmd/daemon
```

Cross-compilation requires the matching C toolchain and decoder libraries
(`libogg`, `libvorbis`, `libflac`, `mpg123`) for the target; see upstream's
[`CROSS_COMPILE.md`](https://github.com/devgianlu/go-librespot/blob/master/CROSS_COMPILE.md)
and `crosscompile.sh`.

After building, rename the output to `librespot-<system>-<arch>` and place
it in this directory. On Debian (and derivatives) the recommended approach
is to install the `go-librespot` package instead, which makes the bundled
binaries unnecessary.
