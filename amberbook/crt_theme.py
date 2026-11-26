"""App-local CRT palettes. Never changes global terminal settings."""

BLACK = "#000000"
BASE = "#0c0800"
PANEL = "#140d00"
RAISED = "#1c1200"
BAR = "#251800"
TITLE_BAR = "#352300"
AMBER = "#ffb000"
YELLOW = "#ffff66"
BRIGHT = "#ffd17a"
MUTED = "#c58b32"
BORDER = "#8c5e18"
SELECTION = "#5c3d0a"

THEME_LABELS = {
    "amber": "Amber",
    "red": "Red",
    "white": "White",
    "green": "Green",
    "color": "Color",
}

PALETTES = {
    "amber": {
        "foreground": AMBER,
        "bright": BRIGHT,
        "muted": MUTED,
        "base": BASE,
        "panel": PANEL,
        "raised": RAISED,
        "bar": BAR,
        "title-bar": TITLE_BAR,
        "border": BORDER,
        "selection": SELECTION,
    },
    "red": {
        "foreground": "#ff3030",
        "bright": "#ff4040",
        "muted": "#cc2424",
        "base": "#0d0000",
        "panel": "#190000",
        "raised": "#240202",
        "bar": "#300303",
        "title-bar": "#400505",
        "border": "#a51818",
        "selection": "#610808",
    },
    "white": {
        "foreground": "#eeeeee",
        "bright": "#ffffff",
        "muted": "#b0b0b0",
        "base": "#090909",
        "panel": "#141414",
        "raised": "#202020",
        "bar": "#2b2b2b",
        "title-bar": "#3b3b3b",
        "border": "#777777",
        "selection": "#454545",
    },
    "green": {
        "foreground": "#00ff41",
        "bright": "#40ff70",
        "muted": "#00b832",
        "base": "#000b02",
        "panel": "#001405",
        "raised": "#001e08",
        "bar": "#00290b",
        "title-bar": "#003b0f",
        "border": "#008f24",
        "selection": "#005718",
    },
    "color": {
        "foreground": "#e6edf3",
        "bright": "#a4caff",
        "muted": "#a0aec0",
        "base": "#090e19",
        "panel": "#111c30",
        "raised": "#19263b",
        "bar": "#20344c",
        "title-bar": "#352b54",
        "border": "#6782a8",
        "selection": "#304b6f",
        "accent": "#6ee7d0",
        "heading": "#ffd580",
    },
}

KITTY_CRT_OPTIONS = {
    "foreground": AMBER,
    "background": BASE,
    "cursor": BRIGHT,
    "cursor_text_color": BLACK,
    "selection_foreground": BLACK,
    "selection_background": AMBER,
    "url_color": BRIGHT,
    "background_opacity": "1.0",
    "cursor_shape": "block",
    "cursor_blink_interval": "0",
    **{
        f"color{index}": color
        for index, color in enumerate(
            (
                BLACK,
                MUTED,
                AMBER,
                AMBER,
                MUTED,
                MUTED,
                AMBER,
                AMBER,
                BORDER,
                BRIGHT,
                BRIGHT,
                BRIGHT,
                AMBER,
                BRIGHT,
                BRIGHT,
                BRIGHT,
            )
        )
    },
}


def app_color_theme(name):
    from textual.theme import Theme

    palette = PALETTES[name]
    foreground = palette["foreground"]
    accent = palette.get("accent", foreground)
    return Theme(
        name=f"{name}-crt",
        primary=accent,
        secondary=palette["muted"],
        accent=palette["bright"],
        foreground=foreground,
        background=palette["base"],
        surface=palette["panel"],
        panel=palette["raised"],
        success=accent,
        warning=palette["bright"],
        error=palette["bright"],
        boost=palette["border"],
        dark=True,
        text_alpha=1.0,
        variables={
            **{f"crt-{key}": value for key, value in palette.items()},
            "crt-amber": foreground,
            "crt-accent": accent,
            "crt-heading": palette.get("heading", foreground),
        },
    )


def amber_crt_theme():
    return app_color_theme("amber")


def kitty_crt_arguments():
    from .preferences import load_preferences

    palette = PALETTES[load_preferences()["theme"]]
    replacements = {
        AMBER: palette["foreground"],
        BASE: palette["base"],
        BRIGHT: palette["bright"],
        MUTED: palette["muted"],
        BORDER: palette["border"],
    }
    return [
        argument
        for key, value in KITTY_CRT_OPTIONS.items()
        for argument in ("--override", f"{key}={replacements.get(value, value)}")
    ]
