#!/bin/bash
# Downloads Google's own SQL tool, which runs our SQL functions on this computer. Free, needs no login.
set -euo pipefail
cd "$(dirname "$0")"

version=2026.12.3
tool=.tools/execute_query
case "$(uname -s)" in
  Linux) file=execute_query_linux checksum=4808f5af785e8a60ad3a6359fafd0cbe1566140ba6ec9870627525fc13c4016b ;;
  Darwin) file=execute_query_macos checksum=34557ee604b7d4c776f07c907406c2796aeacc531d804673ddf4da28fa2bd46b ;;
  *) echo "Only Linux, WSL and Mac are supported."; exit 1 ;;
esac

is_right_file() { [ -f "$1" ] && [ "$(shasum -a 256 "$1" | cut -d' ' -f1)" = "$checksum" ]; }

if is_right_file "$tool"; then echo "The SQL tool is already here."; exit; fi
mkdir -p .tools
curl -fL -sS -o "$tool.download" "https://github.com/google/googlesql/releases/download/$version/$file"
is_right_file "$tool.download" || { echo "The download is damaged. Try again."; rm "$tool.download"; exit 1; }
chmod +x "$tool.download"
mv "$tool.download" "$tool"
