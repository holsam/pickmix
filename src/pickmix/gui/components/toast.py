'''
pickmix: short-lived messages over the main window, also printed to the terminal
'''

# Import external dependencies
import html
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel, QWidget
from shiboken6 import isValid

# Import internal pickmix objects
from pickmix.gui.style import OK, toast_look

# _SHOWN_LINES: most lines of a message the toast shows; stdout always gets all of it
_SHOWN_LINES: int = 8

# _MARGIN: gap in pixels between the toast and the top and right edges of the window
_MARGIN: int = 16

# _MAX_WIDTH: widest the toast grows in pixels before it wraps
_MAX_WIDTH: int = 480

# _MS_PER_CHAR: extra display time per character, so long messages stay up long enough to read
_MS_PER_CHAR: int = 50

# _MAX_MS: longest a message stays up
_MAX_MS: int = 20000

# Toast: a dark rounded label in the top right of its parent that wraps long messages and hides itself
class Toast(QLabel):
    # __init__: hidden until a message is shown
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        toast_look(self)
        self.setWordWrap(True)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    # show_message: show a message in the top right of the parent for at least ms milliseconds, longer for long messages; a saved message starts with a green tick
    def show_message(self, message: str, ms: int = 4000, *, saved: bool = False) -> None:
        # zero width spaces after slashes let long paths wrap
        message = message.replace('/', '/\u200b')
        if saved:
            # rich text only to colour the tick, so the message itself is escaped
            self.setTextFormat(Qt.TextFormat.RichText)
            self.setText(f'<span style="color: {OK}">✓</span>&nbsp; {html.escape(message).replace(chr(10), "<br>")}')
        else:
            self.setTextFormat(Qt.TextFormat.PlainText)
            self.setText(message)
        parent = self.parentWidget()
        self.setMaximumWidth(max(120, min(_MAX_WIDTH, parent.width() - 2 * _MARGIN)))
        self.adjustSize()
        self.move(parent.width() - self.width() - _MARGIN, _MARGIN)
        self.raise_()
        self.show()
        self._timer.start(min(max(ms, len(message) * _MS_PER_CHAR), _MAX_MS))

# _toast: the toast of the main window, set by install
_toast: Toast | None = None

# install: make a toast on a window; notify shows its messages there
def install(window: QWidget) -> Toast:
    global _toast
    _toast = Toast(window)
    return _toast

# notify: print a message to stdout and show its first lines in the toast, if one is installed; saved puts a green tick before it
def notify(message: str, *, saved: bool = False) -> None:
    print(message, flush=True)
    if _toast is None or not isValid(_toast):
        return
    lines = message.splitlines() or ['']
    shown = lines[:_SHOWN_LINES]
    if len(lines) > _SHOWN_LINES:
        shown.append('...')
    _toast.show_message('\n'.join(shown), saved=saved)
