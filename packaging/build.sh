#!/usr/bin/env bash
# Builds the installer for the OS it runs on. Usage: packaging/build.sh 5.14.0
set -euo pipefail
V="$1"
sep=":"; [ "${RUNNER_OS:-}" = "Windows" ] && sep=";"
root="$(pwd)"
[ "${RUNNER_OS:-}" = "Windows" ] && root="$(pwd -W)"
mkdir -p out
pyinstaller --noconfirm --clean --windowed --name PrivateFlow --paths backend \
  --add-data "$root/frontend${sep}frontend" \
  --add-data "$root/backend/config/settings.example.json${sep}backend/config" \
  --collect-all web3 --collect-all eth_account --collect-all eth_hash --collect-all Crypto \
  --collect-submodules uvicorn --collect-submodules adapters --copy-metadata eth_account \
  packaging/desktop.py

case "${RUNNER_OS:-Linux}" in
  Windows)
    ./dist/PrivateFlow/PrivateFlow.exe --smoke
    "C:/Program Files (x86)/Inno Setup 6/ISCC.exe" "//DAppVersion=$V" packaging/windows.iss ;;
  macOS)
    ./dist/PrivateFlow.app/Contents/MacOS/PrivateFlow --smoke
    mkdir dmg && cp -R dist/PrivateFlow.app dmg/ && ln -s /Applications dmg/Applications
    hdiutil create -volname PrivateFlow -srcfolder dmg -ov -format UDZO "out/PrivateFlow-$V-macos-arm64.dmg" ;;
  *)
    ./dist/PrivateFlow/PrivateFlow --smoke
    p=deb; mkdir -p $p/DEBIAN $p/opt $p/usr/share/applications $p/usr/bin
    cp -r dist/PrivateFlow $p/opt/privateflow
    ln -s /opt/privateflow/PrivateFlow $p/usr/bin/privateflow
    printf 'Package: privateflow\nVersion: %s\nArchitecture: amd64\nMaintainer: xilya0x\nDescription: Local crypto route planner\n' "$V" > $p/DEBIAN/control
    printf '[Desktop Entry]\nType=Application\nName=PrivateFlow\nExec=/opt/privateflow/PrivateFlow\nCategories=Finance;\nTerminal=false\n' > $p/usr/share/applications/privateflow.desktop
    dpkg-deb --root-owner-group --build $p "out/privateflow-$V-linux-amd64.deb"
    tar -C dist -czf "out/PrivateFlow-$V-linux-x86_64-portable.tar.gz" PrivateFlow ;;
esac
