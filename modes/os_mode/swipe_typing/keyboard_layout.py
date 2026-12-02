def get_keyboard_layout(screen_width, screen_height):
    layout = []

    KEY_WIDTH = 68
    KEY_HEIGHT = 68
    KEY_SPACING = 10

    rows = [
        "QWERTYUIOP[]",
        "ASDFGHJKL;'",
        "ZXCVBNM,./",
    ]

    # Fix: compute width from longest row length (12 keys), not number of rows (3)
    longest_row_char = max(len(r) for r in rows)
    keyboard_width = (longest_row_char * KEY_WIDTH) + ((longest_row_char - 1) * KEY_SPACING)
    start_x_base = (screen_width - keyboard_width) / 2.0

    num_rows = len(rows)
    keyboard_height = (num_rows * KEY_HEIGHT) + ((num_rows - 1) * KEY_SPACING)
    start_y = screen_height - keyboard_height - 70

    current_y = start_y
    for i, row in enumerate(rows):
        indent = (i * KEY_WIDTH) * 0.45
        current_x = start_x_base + indent

        for char in row:
            layout.append({
                "char": char,
                "x": current_x,
                "y": current_y,
                "width": KEY_WIDTH,
                "height": KEY_HEIGHT,
                "kind": "char",
            })
            current_x += KEY_WIDTH + KEY_SPACING

        # Add dedicated on-screen ENTER key at the right end of row 2
        if i == 1:
            layout.append({
                "char": "ENTER",
                "x": current_x + 6,
                "y": current_y,
                "width": int(KEY_WIDTH * 1.85),
                "height": KEY_HEIGHT,
                "kind": "action",
            })

        current_y += KEY_HEIGHT + KEY_SPACING
    return layout