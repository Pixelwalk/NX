Name:           nx
Version:        0.1.0
Release:        1%{?dist}
Summary:        Native Linux companion app for Nothing audio devices
License:        MIT
BuildArch:      noarch
Source0:        nx-%{version}.tar.gz

Requires:       python3 >= 3.11
Requires:       python3-gobject
Requires:       gtk4
Requires:       libadwaita
Requires:       bluez

%description
GTK4 / Libadwaita desktop companion app supporting Nothing Ear and Headphone
devices over Bluetooth Classic RFCOMM.

%prep
%setup -q -n nx-%{version}

%install
mkdir -p %{buildroot}%{_bindir}
mkdir -p %{buildroot}%{_datadir}/nx/src
mkdir -p %{buildroot}%{_datadir}/nx/assets
mkdir -p %{buildroot}%{_datadir}/applications
mkdir -p %{buildroot}%{_datadir}/icons/hicolor/512x512/apps
mkdir -p %{buildroot}%{_datadir}/icons/hicolor/256x256/apps

cp -r src/nx %{buildroot}%{_datadir}/nx/src/
cp -r assets/devices %{buildroot}%{_datadir}/nx/assets/
install -m 0644 packaging/io.github.pixelwalk.nx.desktop %{buildroot}%{_datadir}/applications/io.github.pixelwalk.nx.desktop
install -m 0644 icons/512x512/apps/nx.png %{buildroot}%{_datadir}/icons/hicolor/512x512/apps/nx.png
install -m 0644 icons/256x256/apps/nx.png %{buildroot}%{_datadir}/icons/hicolor/256x256/apps/nx.png

cat > %{buildroot}%{_bindir}/nx <<'EOF'
#!/usr/bin/env bash
export PYTHONPATH="/usr/share/nx/src${PYTHONPATH:+:${PYTHONPATH}}"
exec python3 -m nx.ui.app "$@"
EOF
chmod 0755 %{buildroot}%{_bindir}/nx

cat > %{buildroot}%{_bindir}/nx-probe <<'EOF'
#!/usr/bin/env bash
export PYTHONPATH="/usr/share/nx/src${PYTHONPATH:+:${PYTHONPATH}}"
exec python3 -m nx.cli_probe "$@"
EOF
chmod 0755 %{buildroot}%{_bindir}/nx-probe

%post
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -t -f %{_datadir}/icons/hicolor || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q %{_datadir}/applications || true
fi

%postun
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -t -f %{_datadir}/icons/hicolor || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q %{_datadir}/applications || true
fi

%files
%{_bindir}/nx
%{_bindir}/nx-probe
%{_datadir}/nx/
%{_datadir}/applications/io.github.pixelwalk.nx.desktop
%{_datadir}/icons/hicolor/512x512/apps/nx.png
%{_datadir}/icons/hicolor/256x256/apps/nx.png
