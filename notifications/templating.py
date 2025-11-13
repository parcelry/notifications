from jinja2 import Environment, StrictUndefined, TemplateError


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


# autoescape is off: mails are plain text.
_env = Environment(autoescape=False, undefined=StrictUndefined)
_env.filters["money"] = money


def render_string(source, context):
    try:
        return _env.from_string(source).render(**context)
    except TemplateError as exc:
        raise RenderError(str(exc) or exc.__class__.__name__) from exc


def render(template, context):
    """Render a templates row, returns (subject, body)."""
    subject = render_string(template["subject"], context)
    body = render_string(template["body"], context)
    return subject.strip(), body
