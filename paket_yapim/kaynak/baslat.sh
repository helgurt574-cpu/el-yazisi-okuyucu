#!/usr/bin/env bash
# Linux: kurulu programı açar (masaüstü simgesi bunu çalıştırır).
cd "$(dirname "$(readlink -f "$0")")" || exit 1
# Qt penceresinin her Ubuntu'da kurulu olmayan kütüphaneleri; Wayland oturumunda doğrudan Wayland kullanılır.
export LD_LIBRARY_PATH="$PWD/qtlib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
[ -n "$WAYLAND_DISPLAY" ] && export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-wayland;xcb}"
exec python/bin/python3 program/calistir.py "$@"
