#!/bin/bash
# Build a double-clickable macOS Tetris.app from tetris.py.
set -euo pipefail
cd "$(dirname "$0")"

APP="Tetris.app"
echo "Removing old build..."
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

echo "Building native launcher..."
LAUNCHER_C="$APP/Contents/MacOS/launcher.c"
cat > "$LAUNCHER_C" <<'EOF'
/*
 * Tetris launcher: resolves the bundled tetris.py next to this executable
 * and runs it with the system Python (which finds pygame in user site-packages).
 * A real Mach-O binary is required because newer macOS versions refuse app
 * bundles whose executable is a shell script.
 */
#include <errno.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static void setup_log(void) {
    const char *home = getenv("HOME");
    if (!home || isatty(STDERR_FILENO)) {
        return;
    }
    char dir[PATH_MAX];
    char file[PATH_MAX];
    snprintf(dir, sizeof(dir), "%s/Library/Logs/Tetris", home);
    snprintf(file, sizeof(file), "%s/tetris.log", dir);
    mkdir(dir, 0755);
    FILE *log = fopen(file, "a");
    if (log) {
        dup2(fileno(log), STDERR_FILENO);
        dup2(fileno(log), STDOUT_FILENO);
        fclose(log);
    }
}

int main(int argc, char **argv) {
    setup_log();

    char exe[PATH_MAX];
    char resolved[PATH_MAX];
    uint32_t size = (uint32_t)sizeof(exe);
    if (_NSGetExecutablePath(exe, &size) != 0) {
        fprintf(stderr, "Tetris: could not resolve executable path\n");
        return 127;
    }
    if (realpath(exe, resolved) == NULL) {
        fprintf(stderr, "Tetris: could not resolve real path\n");
        return 127;
    }
    char *slash = strrchr(resolved, '/');
    if (!slash) {
        fprintf(stderr, "Tetris: unexpected executable path\n");
        return 127;
    }
    *slash = '\0';  // drop the executable name -> .../Contents/MacOS
    slash = strrchr(resolved, '/');
    if (!slash) {
        fprintf(stderr, "Tetris: unexpected executable path\n");
        return 127;
    }
    strcpy(slash + 1, "Resources/tetris.py");  // .../Contents/Resources/tetris.py
    fprintf(stderr, "Tetris: launching %s\n", resolved);

    char **args = calloc((size_t)argc + 2, sizeof(char *));
    if (!args) {
        fprintf(stderr, "Tetris: out of memory\n");
        return 127;
    }
    args[0] = "python3";
    args[1] = resolved;
    for (int i = 1; i < argc; i++) {
        args[i + 1] = argv[i];
    }
    execv("/usr/bin/python3", args);
    fprintf(stderr, "Tetris: failed to exec python3: %s\n", strerror(errno));
    return 127;
}
EOF
clang -O2 -Wall -o "$APP/Contents/MacOS/Tetris" "$LAUNCHER_C"
rm -f "$LAUNCHER_C"

echo "Copying game code..."
cp tetris.py "$APP/Contents/Resources/tetris.py"

echo "Generating icon..."
ICON_PNG="/tmp/tetris_icon_source.png"
rm -f "$ICON_PNG"
python3 - "$ICON_PNG" <<'PY'
import sys
import pygame

SIZE = 1024
RADIUS = 185
CELL = 190
GAP = 14
purple = (150, 60, 220)
cells = [(1, 0), (0, 1), (1, 1), (2, 1)]  # T tetromino

surf = pygame.Surface((SIZE, SIZE), pygame.SRCALPHA)

# Vertical gradient background
for y in range(SIZE):
    t = y / SIZE
    color = (
        int(26 + (10 - 26) * t),
        int(30 + (12 - 30) * t),
        int(58 + (26 - 58) * t),
    )
    pygame.draw.line(surf, color, (0, y), (SIZE, y))

# Rounded-corner mask
mask = pygame.Surface((SIZE, SIZE), pygame.SRCALPHA)
mask.fill((0, 0, 0, 0))
pygame.draw.rect(mask, (255, 255, 255, 255), (0, 0, SIZE, SIZE), border_radius=RADIUS)
surf.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)


def draw_block(x, y, size):
    radius = int(size * 0.18)
    shadow = pygame.Surface((size, size), pygame.SRCALPHA)
    pygame.draw.rect(shadow, (0, 0, 0, 110), (0, 0, size, size), border_radius=radius)
    surf.blit(shadow, (x + 14, y + 22))
    pygame.draw.rect(surf, purple, (x, y, size, size), border_radius=radius)
    light = tuple(min(255, v + 70) for v in purple)
    dark = tuple(max(0, v - 70) for v in purple)
    edge = max(8, size // 12)
    pygame.draw.rect(surf, light, (x + 8, y + 8, size - 16, edge), border_radius=5)
    pygame.draw.rect(surf, light, (x + 8, y + 8, edge, size - 16), border_radius=5)
    pygame.draw.rect(surf, dark, (x + 8, y + size - 8 - edge, size - 16, edge), border_radius=5)
    pygame.draw.rect(surf, dark, (x + size - 8 - edge, y + 8, edge, size - 16), border_radius=5)


total_w = 3 * CELL + 2 * GAP
x0 = (SIZE - total_w) // 2
y0 = (SIZE - (2 * CELL + GAP)) // 2
for cx, cy in cells:
    draw_block(x0 + cx * (CELL + GAP), y0 + cy * (CELL + GAP), CELL)

pygame.image.save(surf, sys.argv[1])
PY

echo "Creating icon set..."
ICONSET_DIR="$(mktemp -d)"
mkdir "$ICONSET_DIR/icon.iconset"
sips -z 16 16 "$ICON_PNG" --out "$ICONSET_DIR/icon.iconset/icon_16x16.png" > /dev/null
sips -z 32 32 "$ICON_PNG" --out "$ICONSET_DIR/icon.iconset/icon_16x16@2x.png" > /dev/null
sips -z 32 32 "$ICON_PNG" --out "$ICONSET_DIR/icon.iconset/icon_32x32.png" > /dev/null
sips -z 64 64 "$ICON_PNG" --out "$ICONSET_DIR/icon.iconset/icon_32x32@2x.png" > /dev/null
sips -z 128 128 "$ICON_PNG" --out "$ICONSET_DIR/icon.iconset/icon_128x128.png" > /dev/null
sips -z 256 256 "$ICON_PNG" --out "$ICONSET_DIR/icon.iconset/icon_128x128@2x.png" > /dev/null
sips -z 256 256 "$ICON_PNG" --out "$ICONSET_DIR/icon.iconset/icon_256x256.png" > /dev/null
sips -z 512 512 "$ICON_PNG" --out "$ICONSET_DIR/icon.iconset/icon_256x256@2x.png" > /dev/null
sips -z 512 512 "$ICON_PNG" --out "$ICONSET_DIR/icon.iconset/icon_512x512.png" > /dev/null
sips -z 1024 1024 "$ICON_PNG" --out "$ICONSET_DIR/icon.iconset/icon_512x512@2x.png" > /dev/null
iconutil -c icns "$ICONSET_DIR/icon.iconset" -o "$APP/Contents/Resources/icon.icns"
rm -rf "$ICONSET_DIR" "$ICON_PNG"

echo "Writing Info.plist..."
cat > "$APP/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key>
    <string>zh_CN</string>
    <key>CFBundleDisplayName</key>
    <string>Tetris</string>
    <key>CFBundleExecutable</key>
    <string>Tetris</string>
    <key>CFBundleIconFile</key>
    <string>icon</string>
    <key>CFBundleIdentifier</key>
    <string>com.local.tetris</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleName</key>
    <string>Tetris</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>1.0</string>
    <key>CFBundleVersion</key>
    <string>1</string>
    <key>LSMinimumSystemVersion</key>
    <string>10.13</string>
    <key>NSHighResolutionCapable</key>
    <true/>
    <key>NSHumanReadableCopyright</key>
    <string>Local Tetris</string>
</dict>
</plist>
EOF

echo "Ad-hoc signing..."
codesign --force --deep -s - "$APP"

echo "Built $APP"
