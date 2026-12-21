{ lib
, stdenv
, python3
, gtk4
, libadwaita
, librsvg
, gdk-pixbuf
, libsoup_3
, gobject-introspection
, wrapGAppsHook4
, hicolor-icon-theme
}:

let
  pythonEnv = python3.withPackages (ps: [ ps.pygobject3 ]);
in
stdenv.mkDerivation {
  pname = "nix-shelf";
  version = "0.1.0";

  src = ./.;

  nativeBuildInputs = [
    wrapGAppsHook4
    gobject-introspection
  ];

  buildInputs = [
    pythonEnv
    gtk4
    libadwaita
    librsvg
    gdk-pixbuf
    libsoup_3
    hicolor-icon-theme
  ];

  dontConfigure = true;
  dontBuild = true;

  installPhase = ''
    runHook preInstall

    mkdir -p $out/lib/nix-shelf $out/bin
    cp -r src ui assets $out/lib/nix-shelf/

    cat << PYEOF > $out/bin/nix-shelf
#!${pythonEnv}/bin/python3
import os
import sys

base = "$out/lib/nix-shelf"
sys.path.insert(0, os.path.join(base, "src"))
sys.path.insert(0, base)

from nix_shelf.app import main
sys.exit(main())
PYEOF
    chmod +x $out/bin/nix-shelf

    mkdir -p $out/share/applications
    cp assets/io.github.saschlik.NixShelf.desktop $out/share/applications/

    mkdir -p $out/share/icons/hicolor/scalable/apps
    cp assets/icons/hicolor/scalable/apps/io.github.saschlik.NixShelf.svg \
      $out/share/icons/hicolor/scalable/apps/

    runHook postInstall
  '';

  meta = with lib; {
    description = "A calm, App-Store-inspired package storefront for NixOS (GTK4 & Libadwaita)";
    homepage = "https://github.com/Saschlik/nix-shelf";
    license = licenses.mpl20;
    platforms = platforms.linux;
    mainProgram = "nix-shelf";
  };
}
