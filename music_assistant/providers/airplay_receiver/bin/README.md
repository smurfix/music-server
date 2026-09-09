# Shairport-Sync Binaries

This directory holds build configuration and instructions for shairport-sync;
it no longer ships a bundled binary.

Linux deployments do not use bundled binaries: the docker image builds shairport-sync
from source in `Dockerfile.base` (see the `shairport-builder` stage), and the provider
finds it via its system PATH lookup. Other Linux installs should install shairport-sync
via their system package manager (on Debian, the `shairport-sync` package, which the
`python3-music-assistant` package Recommends).

## Bundled Binaries

None are bundled. Build instructions for producing a binary yourself (if you wish
to bundle one) are below; otherwise install via your system package manager.

## Installation Options

### Option 1: System Package Manager (Recommended)

The easiest way to use this plugin is to install shairport-sync via your system's package manager:

**Debian/Ubuntu:**
```bash
apt-get update
apt-get install -y shairport-sync
```

**macOS (Homebrew):**
```bash
brew install shairport-sync
```

**Arch Linux:**
```bash
pacman -S shairport-sync
```

### Option 2: Build Static Binaries

If you want to include pre-built binaries with Music Assistant, you'll need to build them yourself. See `build_binaries.sh` for a script that helps with this process.

## Building Shairport-Sync

### Prerequisites

Shairport-sync requires several dependencies:
- OpenSSL
- Avahi (for mDNS/Bonjour)
- ALSA (Linux only)
- libpopt
- libconfig
- libsndfile
- libsoxr (optional, for resampling)

### Build Instructions

#### Linux (Static Build with musl)

```bash
# Install dependencies
apk add --no-cache \
    build-base \
    git \
    autoconf \
    automake \
    libtool \
    alsa-lib-dev \
    libconfig-dev \
    popt-dev \
    openssl-dev \
    avahi-dev \
    libsndfile-dev \
    libsoxr-dev

# Clone and build
git clone https://github.com/mikebrady/shairport-sync.git
cd shairport-sync
git checkout tags/4.3.7  # Use latest stable version
autoreconf -fi
./configure \
    --with-pipe \
    --with-metadata \
    --with-avahi \
    --with-ssl=openssl \
    --with-stdout \
    --with-soxr \
    LDFLAGS="-static"
make
strip shairport-sync

# Copy to provider bin directory
cp shairport-sync ../music_assistant/providers/airplay_receiver/bin/shairport-sync-linux-$(uname -m)
```

#### macOS

```bash
# Install dependencies
brew install autoconf automake libtool pkg-config openssl libsodium libsoxr popt libconfig

# Clone and build
git clone https://github.com/mikebrady/shairport-sync.git
cd shairport-sync
git checkout tags/4.3.7
autoreconf -fi
./configure \
    --with-pipe \
    --with-metadata \
    --with-ssl=openssl \
    --with-stdout \
    --with-soxr \
    PKG_CONFIG_PATH="/opt/homebrew/opt/openssl/lib/pkgconfig"
make
strip shairport-sync

# Copy to provider bin directory
cp shairport-sync ../music_assistant/providers/airplay_receiver/bin/shairport-sync-macos-$(uname -m)
```

## Docker Integration

The Music Assistant base image (`Dockerfile.base`, `shairport-builder` stage) builds
shairport-sync from source with the same configuration as `build_binaries.sh`, so the
binary is always linked against the image's own libraries.

### macOS Binary

No macOS binary is bundled. For macOS development, install shairport-sync via Homebrew:
```bash
brew install shairport-sync
```

**For local Linux development:**
```bash
# Debian/Ubuntu (recommended)
sudo apt-get install shairport-sync

# Arch Linux
sudo pacman -S shairport-sync

# Fedora
sudo dnf install shairport-sync
```

## Notes

- The helper code in `helpers.py` will automatically:
  1. Check for a bundled binary in this directory first (if present)
  2. Fall back to system-installed shairport-sync in PATH (docker image, package managers,
     or the Debian `shairport-sync` package)
- Static linking is not feasible due to shairport-sync's numerous dependencies (glib, openssl, etc.)
