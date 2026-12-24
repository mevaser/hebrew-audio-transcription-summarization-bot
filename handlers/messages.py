"""Telegram transport helpers with a conservative UTF-16 budget."""


def chunks(text, limit=3800):
    line, units = [], 0
    for char in text:
        width = 2 if ord(char) > 65535 else 1
        if units + width > limit:
            part = ''.join(line).strip()
            if part:
                yield part
            line, units = [], 0
        line.append(char)
        units += width
    part = ''.join(line).strip()
    if part:
        yield part
