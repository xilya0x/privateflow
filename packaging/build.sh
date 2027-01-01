#!/usr/bin/env bash
# Builds the installer for the OS it runs on. Usage: packaging/build.sh 5.14.0
set -euo pipefail
V="$1"
sep=":"; [ "${RUNNER_OS:-}" = "Windows" ] && sep=";"
root="$(pwd)"
[ "${RUNNER_OS:-}" = "Windows" ] && root="$(pwd -W)"
mkdir -p out
case "${RUNNER_ARCH:-X64}" in ARM64) arch=arm64 ;; *) arch=x64 ;; esac
icon="$root/packaging/icon.ico"
[ "${RUNNER_OS:-}" = "macOS" ] && icon="$root/packaging/icon.icns"
pyinstaller --noconfirm --clean --windowed --name PrivateFlow --paths backend \
  --icon "$icon" --add-data "$root/packaging/icon.png${sep}." \
  --add-data "$root/frontend${sep}frontend" \
  --add-data "$root/backend/config/settings.example.json${sep}backend/config" \
  --collect-all web3 --collect-all eth_account --collect-all eth_hash --collect-all Crypto \
  --collect-submodules uvicorn --collect-submodules adapters --copy-metadata eth_account \
  packaging/desktop.py

case "${RUNNER_OS:-Linux}" in
  Windows)
    ./dist/PrivateFlow/PrivateFlow.exe --smoke
    "C:/Program Files (x86)/Inno Setup 6/ISCC.exe" "//DAppVersion=$V" "//DArch=$arch" packaging/windows.iss ;;
  macOS)
    ./dist/PrivateFlow.app/Contents/MacOS/PrivateFlow --smoke
    mkdir dmg && cp -R dist/PrivateFlow.app dmg/ && ln -s /Applications dmg/Applications
    hdiutil create -volname PrivateFlow -srcfolder dmg -ov -format UDZO "out/PrivateFlow-$V-macos-$arch.dmg" ;;
  *)
    ./dist/PrivateFlow/PrivateFlow --smoke
    deb=amd64; cpu=x86_64; [ "$arch" = arm64 ] && { deb=arm64; cpu=aarch64; }
    p=deb; mkdir -p $p/DEBIAN $p/opt $p/usr/share/applications $p/usr/bin $p/usr/share/icons/hicolor/scalable/apps
    cp packaging/icon.svg $p/usr/share/icons/hicolor/scalable/apps/privateflow.svg
    cp -r dist/PrivateFlow $p/opt/privateflow
    ln -s /opt/privateflow/PrivateFlow $p/usr/bin/privateflow
    printf 'Package: privateflow\nVersion: %s\nArchitecture: %s\nMaintainer: xilya0x\nDescription: Local crypto route planner\n' "$V" "$deb" > $p/DEBIAN/control
    printf '[Desktop Entry]\nType=Application\nName=PrivateFlow\nIcon=privateflow\nExec=/opt/privateflow/PrivateFlow\nCategories=Finance;\nTerminal=false\n' > $p/usr/share/applications/privateflow.desktop
    dpkg-deb --root-owner-group --build $p "out/privateflow-$V-linux-$deb.deb"
    tar -C dist -czf "out/PrivateFlow-$V-linux-$cpu-portable.tar.gz" PrivateFlow ;;
esac
