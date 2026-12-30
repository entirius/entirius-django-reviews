# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Review text is plain text: markup is dropped on write, not escaped, so every client escapes it once on display."""

import re

_LINE_BREAK = re.compile(r"<br\s*/?>|</p\s*>", re.IGNORECASE)
_TAG = re.compile(r"<[a-z/!?][^<>]*>", re.IGNORECASE)
_TAG_START = re.compile(r"<(?=[a-z/!?])", re.IGNORECASE)
_HARMLESS_LESS_THAN = "\u2039"  # looks like "<", never opens a tag


def to_plain_text(value: str | None) -> str | None:
    """Drop HTML tags; ``5 < 10``, ``<3`` and ``&`` stay as typed, entities are neither added nor decoded.

    A ``<`` that could still open a tag (unclosed, or left by nested tags) is replaced. The result is never longer
    than the input and cleaning it again changes nothing, so it is safe on every save.
    """
    if not isinstance(value, str):
        return value
    text = _TAG.sub("", _LINE_BREAK.sub("\n", value))
    return _TAG_START.sub(_HARMLESS_LESS_THAN, text).strip()
