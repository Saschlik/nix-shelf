{
  description = "Nix Shelf — A calm, App-Store-inspired package storefront for NixOS (GTK4 & Libadwaita)";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  };

  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAllSystems = nixpkgs.lib.genAttrs systems;
      mkPkg = system: nixpkgs.legacyPackages.${system}.callPackage ./default.nix { };
    in
    {
      packages = forAllSystems (system:
        let
          nix-shelf = mkPkg system;
        in
        {
          default = nix-shelf;
          nix-shelf = nix-shelf;
        }
      );

      apps = forAllSystems (system: {
        default = {
          type = "app";
          program = "${self.packages.${system}.nix-shelf}/bin/nix-shelf";
          meta.description = "Launch Nix Shelf";
        };
      });

      checks = forAllSystems (system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
        in
        {
          package = self.packages.${system}.nix-shelf;
          tests = pkgs.runCommand "nix-shelf-tests" {
            nativeBuildInputs = [ pkgs.python3 ];
          } ''
            export HOME="$TMPDIR/home"
            mkdir -p "$HOME"
            PYTHONPATH="${./src}:${./.}" python3 -m unittest discover -s "${./tests}" -v
            touch "$out"
          '';
        }
      );

      devShells = forAllSystems (system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
        in
        {
          default = pkgs.mkShell {
            nativeBuildInputs = with pkgs; [
              wrapGAppsHook4
              gobject-introspection
              ruff
            ];
            buildInputs = with pkgs; [
              gtk4
              libadwaita
              librsvg
              libsoup_3
              gdk-pixbuf
              (python3.withPackages (ps: [
                ps.pygobject3
              ]))
            ];
          };
        }
      );

      nixosModules.default = { config, lib, pkgs, ... }:
        let
          cfg = config.programs.nix-shelf;
        in
        {
          options.programs.nix-shelf = {
            enable = lib.mkEnableOption "Nix Shelf graphical package storefront";
            package = lib.mkOption {
              type = lib.types.package;
              default = self.packages.${pkgs.stdenv.hostPlatform.system}.nix-shelf;
              description = "The nix-shelf package to install.";
            };
          };

          config = lib.mkIf cfg.enable {
            environment.systemPackages = [ cfg.package ];
          };
        };

      homeManagerModules.default = { config, lib, pkgs, ... }:
        let
          cfg = config.programs.nix-shelf;
        in
        {
          options.programs.nix-shelf = {
            enable = lib.mkEnableOption "Nix Shelf graphical package storefront";
            package = lib.mkOption {
              type = lib.types.package;
              default = self.packages.${pkgs.stdenv.hostPlatform.system}.nix-shelf;
              description = "The nix-shelf package to install.";
            };
          };

          config = lib.mkIf cfg.enable {
            home.packages = [ cfg.package ];
          };
        };
    };
}
