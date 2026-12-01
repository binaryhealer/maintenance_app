import base64
import binascii
from io import BytesIO

import frappe
from frappe.model.document import Document
from PIL import Image, UnidentifiedImageError


MAX_SIGNATURE_BYTES = 2 * 1024 * 1024
MAX_SIGNATURE_PIXELS = 4_000_000


def _validate_signature_image(value, label):
    """Reject malformed or fully transparent PNG signatures."""
    if not value:
        return

    if not isinstance(value, str):
        frappe.throw(
            f"{label}: Invalid signature format.",
            frappe.ValidationError,
        )

    value = value.strip()

    if value.startswith("data:"):
        prefix, separator, value = value.partition(",")

        if not separator or prefix.lower() != "data:image/png;base64":
            frappe.throw(
                f"{label}: Expected a PNG signature image.",
                frappe.ValidationError,
            )

    # Check encoded length before decoding.
    if len(value) > (MAX_SIGNATURE_BYTES * 4 // 3 + 8):
        frappe.throw(
            f"{label}: Signature image is too large.",
            frappe.ValidationError,
        )

    try:
        image_bytes = base64.b64decode(value, validate=True)

        if not image_bytes or len(image_bytes) > MAX_SIGNATURE_BYTES:
            frappe.throw(
                f"{label}: Invalid signature image size.",
                frappe.ValidationError,
            )

        with Image.open(BytesIO(image_bytes)) as image:
            if image.format != "PNG":
                frappe.throw(
                    f"{label}: Signature must be a PNG image.",
                    frappe.ValidationError,
                )

            if image.width * image.height > MAX_SIGNATURE_PIXELS:
                frappe.throw(
                    f"{label}: Signature image is too large.",
                    frappe.ValidationError,
                )

            image.load()
            rgba = image.convert("RGBA")

            if rgba.getchannel("A").getbbox() is None:
                frappe.throw(
                    f"{label}: Signature is blank. Please sign again.",
                    frappe.ValidationError,
                )

    except (ValueError, binascii.Error, UnidentifiedImageError, OSError):
        frappe.throw(
            f"{label}: Invalid signature image. Please sign again.",
            frappe.ValidationError,
        )


class MissionIntervention(Document):
    def validate(self):
        self.validate_signature_images()

    def validate_signature_images(self):
        previous = self.get_doc_before_save()

        for fieldname, label in (
            ("custom_client_signature", "Client Signature"),
            ("custom_tech_signature", "Technician Signature"),
        ):
            current = self.get(fieldname)
            old = previous.get(fieldname) if previous else None

            # Unsigned interventions are allowed.
            # Validate changed images; don't block unrelated
            # edits to legacy records with old signatures.
            if current and current != old:
                _validate_signature_image(current, label)
