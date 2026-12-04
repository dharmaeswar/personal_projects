#!/usr/bin/env bash
# Run the Parcel Shipment Tracking API test suite (30 xUnit tests).
set -euo pipefail
cd "$(dirname "$0")"
export DOTNET_CLI_TELEMETRY_OPTOUT=1
# The vstest testhost talks to the console over 127.0.0.1; an egress proxy in
# the environment breaks that connection, so run the tests proxy-free.
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy
# The .NET SDK installs under $HOME/.dotnet when not on PATH.
command -v dotnet >/dev/null 2>&1 || export PATH="$HOME/.dotnet:$PATH"
dotnet test --framework net8.0 "$@"
