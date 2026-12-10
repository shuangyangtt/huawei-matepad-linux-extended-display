Name:           padscreen
Version:        @VERSION@
Release:        1%{?dist}
Summary:        Use a USB-connected Android tablet as an extended monitor on GNOME (Wayland)
Summary(zh_CN): 把 USB 连接的安卓平板变成 GNOME（Wayland）的扩展屏
License:        GPL-3.0-or-later
URL:            https://github.com/shuangyangtt/huawei-matepad-linux-extended-display
Source0:        padscreen-root-%{version}.tar.gz
BuildArch:      noarch

Requires:       python3-gobject
Requires:       gstreamer1-plugins-base
Requires:       gstreamer1-plugins-bad-free
Requires:       pipewire-gstreamer
Requires:       android-tools
Requires:       libnotify
Requires:       polkit
Requires:       gnome-shell

# 预编译的 APK 和固件文件不要动
%global __brp_python_bytecompile %{nil}
%global __os_install_post %{nil}

%description
PadScreen turns a USB-connected Android tablet into a real extended monitor
for GNOME on Wayland: a ghost HDMI monitor (runtime EDID, 90 Hz) is recorded
with Mutter ScreenCast, encoded with VA-API H.265 and streamed over adb to the
tablet app, which decodes it in hardware. Touch and stylus input go back
through Mutter RemoteDesktop.

H.265 VA-API encoding needs a mesa build with HEVC encode enabled
(on Fedora: mesa-va-drivers-freeworld from RPM Fusion).

%prep
%setup -q -c -n padscreen-root

%install
cp -a . %{buildroot}/

%post
udevadm control --reload >/dev/null 2>&1 || :

%files
/usr/bin/padscreen
/usr/share/padscreen
/usr/libexec/padscreen
/usr/lib/firmware/edid/padscreen.bin
/usr/lib/udev/rules.d/99-padscreen-hotplug.rules
/usr/share/polkit-1/actions/io.github.padscreen.ghost.policy
/usr/share/applications/padscreen.desktop
/usr/share/icons/hicolor/scalable/apps/padscreen.svg
%doc /usr/share/doc/padscreen

%changelog
* Thu Dec 10 2026 Shuang Yang - 1.5-1
- New app icon and README cover image
* Thu Dec 10 2026 Shuang Yang - 1.4-1
- High-refresh mode (PAD_HZ=144): 2400x1600 ghost monitor at 144 Hz; tablet decoder at full speed (~10 ms)
* Thu Dec 10 2026 Shuang Yang - 1.3-1
- Tablet scale follows the primary screen, fixing partial fullscreen in XWayland apps such as WPS
* Thu Dec 10 2026 Shuang Yang - 1.2-1
- Packaged as RPM/DEB: pkexec + polkit for the ghost monitor, auto-detect free HDMI port, bundled tablet APK
* Thu Dec 10 2026 Shuang Yang - 1.1-1
- Touch and stylus input; supervisor restart, adb watchdog, backlog dropping
* Thu Dec 10 2026 Shuang Yang - 1.0-1
- Ghost HDMI monitor at 90 Hz, H.265 zero-copy capture, tablet on the left
