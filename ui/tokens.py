"""Single source of numeric spacing, radii, and layout constants for Nix Shelf."""

SPACE = {
    "xs": 4,
    "sm": 8,
    "md": 12,
    "lg": 16,
    "xl": 24,
    "xxl": 32,
    "xxxl": 44,
}

# Capsular pills (999) + G11 max radius (18px) for large cards & sheets
RADIUS = {
    "chip": 8,
    "control": 12,
    "card": 16,
    "hero": 18,
    "pill": 999,
}

WINDOW_DEFAULT = (1180, 820)
WINDOW_MIN = (540, 480)
CONTENT_MAX = 1140

CATEGORIES: list[dict[str, str]] = [
    {"id": "Graphics", "key": "graphics", "icon": "applications-graphics-symbolic", "css": "cat-graphics"},
    {"id": "AudioVideo", "key": "audiovideo", "icon": "applications-multimedia-symbolic", "css": "cat-audiovideo"},
    {"id": "Development", "key": "development", "icon": "applications-engineering-symbolic", "css": "cat-development"},
    {"id": "Game", "key": "game", "icon": "applications-games-symbolic", "css": "cat-game"},
    {"id": "Office", "key": "office", "icon": "x-office-document-symbolic", "css": "cat-office"},
    {"id": "Network", "key": "network", "icon": "network-workgroup-symbolic", "css": "cat-network"},
    {"id": "Education", "key": "education", "icon": "applications-science-symbolic", "css": "cat-education"},
    {"id": "Science", "key": "science", "icon": "applications-utilities-symbolic", "css": "cat-science"},
    {"id": "System", "key": "system", "icon": "preferences-system-symbolic", "css": "cat-system"},
    {"id": "Utility", "key": "utility", "icon": "applications-accessories-symbolic", "css": "cat-utility"},
]

TRENDING_SEARCHES = (
    "Blender",
    "Zed",
    "OBS Studio",
    "Firefox",
    "Krita",
    "Obsidian",
    "Neovim",
    "LocalSend",
    "VLC",
    "KeePassXC",
    "Darktable",
    "Steam",
)
