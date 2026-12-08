#!/usr/bin/env bash
# Runs the full test suite for the Telecom Order Management Microservice.
# Requires Java 17+ and Maven 3.9+ on PATH.
#
# Environment note (this VM, Dec 2026): the default `java` is a JRE-only
# JDK 21 install with no javac, so Maven must run on the JDK 17 install; and
# the populated Maven repo lives under /home/hatch/.m2 while Maven as root
# defaults to /root/.m2, so both flags below are needed here.
set -euo pipefail
cd "$(dirname "$0")"
export JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
mvn -o -s /home/hatch/.m2/settings.xml -Dmaven.repo.local=/home/hatch/.m2/repository test
