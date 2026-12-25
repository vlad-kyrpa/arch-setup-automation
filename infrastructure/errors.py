"""Exceptions that steps raise to report their outcome."""


class SetupError(Exception):
    """An expected failure. Its message is shown without a traceback."""


class ConfigError(SetupError):
    """A config.yaml is malformed or refers to something that does not exist."""


class CommandError(SetupError):
    """A command exited with a non-zero status."""

    def __init__(self, command: str, returncode: int, tail: list[str]):
        self.command = command
        self.returncode = returncode
        self.tail = tail
        detail = "\n".join(f"    {line}" for line in tail)
        message = f"command failed (exit {returncode}): {command}"
        super().__init__(f"{message}\n{detail}" if detail else message)


class SkipStep(Exception):
    """Raise inside a step to stop it without failing, e.g. when it needs a
    graphical session that is not available yet. The step is reported as
    ``status`` and runs again on the next invocation."""

    def __init__(self, reason: str, status: str = "skipped"):
        super().__init__(reason)
        self.status = status
