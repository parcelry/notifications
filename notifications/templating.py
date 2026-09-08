from jinja2 import TemplateError
from jinja2.sandbox import SandboxedEnvironment


class RenderError(Exception):
    pass


def money(cents):
    """12345 -> '123.45'"""
    if cents is None or cents == "":
        return ""
    try:
        cents = int(cents)
    except (TypeError, ValueError):
        return str(cents)
    sign = "-" if cents < 0 else ""
    return "%s%d.%02d" % (sign, abs(cents) // 100, abs(cents) % 100)


# Templates are edited through the API, so they never get the real
# environment. autoescape is off: mails are plain text.
_env = SandboxedEnvironment(autoescape=False, keep_trailing_newline=False)
_env.filters["money"] = money


def validate(source):
    """Raise RenderError when the template does not compile."""
    try:
        _env.from_string(source)
    except TemplateError as exc:
        raise RenderError(str(exc) or exc.__class__.__name__) from exc


def render_string(source, context):
    try:
        return _env.from_string(source).render(**context)
    except TemplateError as exc:
        # SecurityError is a TemplateError as well
        raise RenderError(str(exc) or exc.__class__.__name__) from exc
    except Exception as exc:  # e.g. TypeError from a filter on odd payloads
        raise RenderError("%s: %s" % (exc.__class__.__name__, exc)) from exc


def render(template, context):
    """Render a templates row, returns (subject, body)."""
    subject = render_string(template["subject"], context)
    body = render_string(template["body"], context)
    # A subject must stay on one line.
    subject = " ".join(subject.split())
    return subject, body
