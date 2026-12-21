# Nix Shelf

A calm, borderless, App-Store-inspired graphical package storefront for **NixOS** — built with **GTK4** and **Libadwaita**.

> **English & Deutsch** · Works on **any NixOS setup** (plain `configuration.nix`, Flakes, Home Manager, or BalonixOS).

## Highlights

- **Discover** — Editorial hero spotlight, interactive category chips, 3-column Top Charts, Trending & Recently Updated carousels.
- **Categories** — Browsable App Store grid across Graphics, Audio & Video, Games, Development, Office, Network, Education, Science, System & Utilities.
- **Instant Search** — Combines a fast local `nixpkgs` index (all 120k+ packages, including CLI & dev tools) with rich AppStream metadata from the public [Flathub API v2](https://flathub.org/api/v2) for HD icons, screenshots, developer names, verified badges, and release notes. Privacy toggle included to run strictly offline / local-only.
- **Rich App Detail Pages** — Large app icon, screenshot gallery with zoom lightbox, license/FOSS & source badges, release notes, and copyable Nix attribute snippet.
- **Declarative by Default** — Safely edits your Nix package list (`environment.systemPackages`, `home.packages`, `users.users.<name>.packages`, or `balonix.personal.packages`) with atomic writes, syntax validation (`nix-instantiate --parse`), and a live unified diff preview before applying.
- **All NixOS Install Methods in One Place** — Temporary `nix run` launch, interactive `nix shell` in your terminal, persistent `nix profile` install/remove, legacy `nix-env` detection & cleanup, one-click **Move to `.nix`** migration from imperative installs to declarative config, and optional **Flatpak** support.
- **Strict Unfree & Privacy Controls** — Turning off proprietary packages also stops passing `NIXPKGS_ALLOW_UNFREE=1` / `--impure` to Nix commands. Online metadata fetching can be disabled completely in Preferences.
- **Borderless Design & Dynamic Theming** — Flat surface hierarchy with zero borders (`border: none`). Adapts natively to Libadwaita Light/Dark on every NixOS desktop, and picks up **Matugen** Material 3 palettes live when present.

## Quick Start

### Try right now (no installation)
```bash
nix run github:Saschlik/nix-shelf
```

### Add to a NixOS Flake
```nix
{
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    nix-shelf = {
      url = "github:Saschlik/nix-shelf";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs = { nixpkgs, nix-shelf, ... }: {
    nixosConfigurations.my-host = nixpkgs.lib.nixosSystem {
      system = "x86_64-linux";
      modules = [
        nix-shelf.nixosModules.default
        { programs.nix-shelf.enable = true; }
      ];
    };
  };
}
```

### Home Manager
```nix
imports = [ inputs.nix-shelf.homeManagerModules.default ];
programs.nix-shelf.enable = true;
```

### CLI Options
```bash
nix-shelf                    # Open Discover
nix-shelf --tab=categories   # Open Categories (discover | categories | search | installed)
nix-shelf --search=blender   # Jump directly to search results
nix-shelf --app=blender      # Open an app detail page directly
```

## Metadata Notice

When online metadata is enabled, icons, screenshots, descriptions, and release notes are fetched on demand at runtime from the public [Flathub API v2](https://flathub.org/api/v2) (AppStream metadata, typically `CC0-1.0` / `FSFAP`). No third-party app icons or screenshots are bundled in this repository. **Nix Shelf is an unofficial client and is not affiliated with or endorsed by Flathub.**

## License

Licensed under the [Mozilla Public License 2.0 (MPL-2.0)](LICENSE).
