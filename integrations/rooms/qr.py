"""Render an app-owned invitation as a scannable QR code."""

from io import BytesIO


def qr_png(invite):
    import segno

    output = BytesIO()
    code = segno.make_qr(invite, error="M")
    code.save(output, kind="png", scale=8, border=4, dark="#000000", light="#ffffff")
    return output.getvalue()
