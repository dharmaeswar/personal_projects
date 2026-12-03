#!/usr/bin/env bash
# Runs the full test suite for the Voice Intelligence API.
# Requires Java 17+ and Maven 3.9+ on PATH.
# Uses the shared local repo explicitly: this VM runs builds as root, whose
# default repo (/root/.m2) is empty, while the populated repo lives under $HOME.
set -euo pipefail
cd "$(dirname "$0")"
mvn -B -o -Dmaven.repo.local="$HOME/.m2/repository" test
