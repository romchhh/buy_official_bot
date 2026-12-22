inline_enabled = False


def set_inline_enabled(value: bool) -> None:
    global inline_enabled
    inline_enabled = bool(value)


def is_inline_enabled() -> bool:
    return inline_enabled
