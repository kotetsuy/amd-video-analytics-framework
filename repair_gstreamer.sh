#!/usr/bin/env bash
# Run directly to refresh the registry, or source from start_all.sh under its lock.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    mkdir -p "$ROOT/artifacts/video-demo/run"
    exec 9>"$ROOT/artifacts/video-demo/run/control.lock"
    flock -n 9 || { echo "AMDNVR の起動・停止処理中です。" >&2; exit 1; }
fi
source "$ROOT/scripts/env.sh"

# The host Mesa VA driver needs its matching libdrm even after MobileCLIP
# rewrites LD_LIBRARY_PATH. Keep the override local to the demo processes.
drm_dir=/usr/lib/x86_64-linux-gnu
for lib in libdrm.so.2 libdrm_amdgpu.so.1; do
    [[ -r "$drm_dir/$lib" ]] || { echo "Missing $drm_dir/$lib" >&2; exit 1; }
done
export LD_PRELOAD="$drm_dir/libdrm.so.2:$drm_dir/libdrm_amdgpu.so.1${LD_PRELOAD:+:$LD_PRELOAD}"
export GST_REGISTRY="$ROOT/.deps/gst-registry-nvr.bin"
export GST_REGISTRY_1_0="$GST_REGISTRY"
inspect="$ROOT/.deps/prefix/bin/gst-inspect-1.0"
[[ -x "$inspect" ]] || { echo "Missing $inspect" >&2; exit 1; }

rebuild_nvr_registry() (
    tmp=$(mktemp -d "$ROOT/.deps/nvr-gst.XXXXXXXX")
    trap 'rm -f -- "$tmp/registry.bin"; rmdir -- "$tmp"' EXIT
    export GST_REGISTRY="$tmp/registry.bin" GST_REGISTRY_1_0="$tmp/registry.bin"
    for element in vah264dec rtspsrc rtph264depay h264parse; do
        "$inspect" "$element" >/dev/null || {
            echo "$element を登録できません。GPU へのアクセス権と Mesa を確認してください。" >&2
            exit 1
        }
    done
    [[ -s "$tmp/registry.bin" ]]
    mv -fT -- "$tmp/registry.bin" "$ROOT/.deps/gst-registry-nvr.bin"
    echo "AMDNVR 用 GStreamer レジストリを更新しました (vah264dec OK)。"
)

if [[ "${BASH_SOURCE[0]}" == "$0" || ! -s "$GST_REGISTRY" ]] ||
   ! "$inspect" vah264dec >/dev/null 2>&1; then
    rebuild_nvr_registry
fi
