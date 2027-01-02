"""Shared renderer for packaged Markdown templates."""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined


_TEMPLATE_ENVIRONMENT = Environment(
    loader=FileSystemLoader(Path(__file__).parents[1] / "templates"),
    autoescape=False,
    undefined=StrictUndefined,
    keep_trailing_newline=False,
)


def render_template(template_name: str, **context) -> str:
    """Render a packaged Markdown template with the supplied report context."""
    template = _TEMPLATE_ENVIRONMENT.get_template(template_name)
    return template.render(**context)
