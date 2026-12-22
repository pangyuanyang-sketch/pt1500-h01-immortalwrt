#!/usr/bin/env bash
# Called from the upstream build root, before defconfig.
set -euo pipefail

case "${1:-}" in
  detect)
    if [ -f target/linux/taurus/Makefile ] && grep -Eq '^BOARD[[:space:]]*:=[[:space:]]*taurus[[:space:]]*$' target/linux/taurus/Makefile; then
      printf '%s\n' taurus
    elif [ -f target/linux/rtl9617c/Makefile ] && grep -Eq '^BOARD[[:space:]]*:=[[:space:]]*rtl9617c[[:space:]]*$' target/linux/rtl9617c/Makefile; then
      printf '%s\n' rtl9617c
    else
      echo "Unsupported upstream target layout: expected taurus or rtl9617c" >&2
      exit 1
    fi
    ;;
  config)
    target="${2:?target required}"
    seed="${3:?config seed required}"
    case "$target" in taurus|rtl9617c) ;; *) echo "Invalid target: $target" >&2; exit 1;; esac
    # Convert only target Kconfig symbols, not feed/package IDs or device IDs.
    sed -E "s/^(# )?(CONFIG_TARGET(_DEVICE)?_)(rtl9617c|taurus)([_=])/\\1\\2${target}\\5/" "$seed"
    ;;
  *) echo "Usage: $0 detect | config TARGET SEED" >&2; exit 2 ;;
esac
