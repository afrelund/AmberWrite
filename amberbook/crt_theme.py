"""App-local amber phosphor colors. Never changes global terminal settings."""

BLACK = "#000000"
BASE = "#0c0800"
PANEL = "#140d00"
RAISED = "#1c1200"
BAR = "#251800"
TITLE_BAR = "#352300"
AMBER = "#ffb000"
BRIGHT = "#ffd17a"
MUTED = "#c58b32"
BORDER = "#8c5e18"
SELECTION = "#5c3d0a"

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


def amber_crt_theme():
    from textual.theme import Theme

    return Theme(
        name="amber-crt",
        primary=AMBER,
        secondary=MUTED,
        accent=BRIGHT,
        foreground=AMBER,
        background=BASE,
        surface=PANEL,
        panel=RAISED,
        success=AMBER,
        warning=BRIGHT,
        error=BRIGHT,
        boost=BORDER,
        dark=True,
        text_alpha=1.0,
    )


def kitty_crt_arguments():
    return [
        argument
        for key, value in KITTY_CRT_OPTIONS.items()
        for argument in ("--override", f"{key}={value}")
    ]
