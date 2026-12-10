import segno
from django import template
from django.utils.safestring import mark_safe

register = template.Library()


@register.simple_tag
def qr_svg(data, scale=3):
    """Inline SVG QR code (no image files, prints crisply)."""
    svg = segno.make(str(data), error="m").svg_inline(scale=scale, dark="#0b0b0c", light="#ffffff", border=1)
    return mark_safe(svg)
