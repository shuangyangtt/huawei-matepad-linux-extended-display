#!/bin/bash
# 打包：平板 APK + Fedora RPM + Debian/Ubuntu DEB，产物放 dist/
# 需要：Android SDK（编 APK）、rpmbuild、ar、tar
set -e
cd "$(dirname "$0")/.."
VER=$(cat VERSION)
DIST=$PWD/dist; ROOT=$DIST/root
rm -rf "$DIST"; mkdir -p "$ROOT"

# 1. 平板 App（版本号跟 VERSION 走）
sed -i "s/versionName = \".*\"/versionName = \"$VER\"/" app/build.gradle.kts
./gradlew -q assembleRelease
cp app/build/outputs/apk/release/app-release.apk "$DIST/padscreen-$VER.apk"

# 2. 安装目录树
d() { install -d "$ROOT/$1"; }
d usr/bin; d usr/share/padscreen; d usr/libexec/padscreen; d usr/lib/firmware/edid; d usr/lib/udev/rules.d
d usr/share/polkit-1/actions; d usr/share/applications; d usr/share/icons/hicolor/scalable/apps; d usr/share/doc/padscreen
install -m755 host/padscreen-launcher.sh "$ROOT/usr/bin/padscreen"
install -m755 host/padscreen.py host/layout.py host/make_edid.py "$ROOT/usr/share/padscreen/"
install -m644 "$DIST/padscreen-$VER.apk" "$ROOT/usr/share/padscreen/padscreen.apk"
install -m755 host/ghost.sh "$ROOT/usr/libexec/padscreen/padscreen-ghost"
install -m644 host/padscreen-edid.bin "$ROOT/usr/lib/firmware/edid/padscreen.bin"
install -m644 packaging/99-padscreen-hotplug.rules "$ROOT/usr/lib/udev/rules.d/"
install -m644 packaging/io.github.padscreen.ghost.policy "$ROOT/usr/share/polkit-1/actions/"
install -m644 host/padscreen.desktop "$ROOT/usr/share/applications/"
install -m644 icon.svg "$ROOT/usr/share/icons/hicolor/scalable/apps/padscreen.svg"
install -m644 README.md DEVLOG.md LICENSE "$ROOT/usr/share/doc/padscreen/"

# 3. RPM（Fedora）
RB=$DIST/rpmbuild; mkdir -p "$RB"/{SOURCES,SPECS,BUILD,RPMS,SRPMS}
tar czf "$RB/SOURCES/padscreen-root-$VER.tar.gz" -C "$ROOT" .
sed "s/@VERSION@/$VER/" packaging/padscreen.spec > "$RB/SPECS/padscreen.spec"
rpmbuild -bb --define "_topdir $RB" "$RB/SPECS/padscreen.spec" >/dev/null
cp "$RB"/RPMS/noarch/padscreen-*.rpm "$DIST/"

# 4. DEB（Debian/Ubuntu），不依赖 dpkg-deb：deb 就是 ar 包着 control 和 data 两个 tar
DB=$DIST/deb; mkdir -p "$DB/control"
SIZE=$(du -sk "$ROOT" | cut -f1)
sed "s/@VERSION@/$VER/; s/@SIZE@/$SIZE/" packaging/debian-control > "$DB/control/control"
install -m755 packaging/debian-postinst "$DB/control/postinst"
(cd "$ROOT" && find . -type f ! -path ./DEBIAN | sed 's|^\./||' | xargs md5sum > "$DB/control/md5sums")
echo 2.0 > "$DB/debian-binary"
tar czf "$DB/control.tar.gz" --owner=0 --group=0 -C "$DB/control" .
tar czf "$DB/data.tar.gz" --owner=0 --group=0 -C "$ROOT" ./usr
(cd "$DB" && rm -f "$DIST/padscreen_${VER}_all.deb" && ar rc "$DIST/padscreen_${VER}_all.deb" debian-binary control.tar.gz data.tar.gz)

rm -rf "$ROOT" "$RB" "$DB"
ls -la "$DIST"
