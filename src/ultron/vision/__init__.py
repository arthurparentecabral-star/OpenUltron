"""Ultron's eyes: find things on the screen before acting on them.

Layers, cheapest and most exact first (locate.find tries them in this order):

1. UI Automation (desktop_control): the accessibility tree; exact names and rectangles.
2. Windows OCR (ocr): text drawn on screen in apps without accessibility info.
3. OmniParser icon detector (icons, optional): boxes around unlabeled icons/buttons.
4. Local vision model (locate): picks the numbered box that matches a description.

diff tells whether the screen changed after an action (the executor's check).
Everything runs on this PC; screenshots never leave it.
"""
