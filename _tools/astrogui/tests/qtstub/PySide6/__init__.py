"""A stand-in for PySide6, for smoke-testing AstroProc's logic where Qt can't be installed.

Widgets that hold values (line edits, check boxes, combo boxes, lists, trees ...)
behave like the real ones; everything else accepts any call and does nothing.
It checks AstroProc's own logic, not its use of the Qt API.
"""
__version__ = "stub"
