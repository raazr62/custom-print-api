from rest_framework.response import Response
from rest_framework import status
from django.core.mail import EmailMultiAlternatives
from cloudinary.utils import cloudinary_url
from django.utils.html import format_html

# Response Success
def success(data=None, message="Success", status_code=status.HTTP_200_OK):
    return Response({
        "status": status_code,
        "success": True,
        "message": message,
        "data": data
    }, status=status_code)

# Response error
def error(message="Error", errors=None, status_code=status.HTTP_400_BAD_REQUEST):
    return Response({
        "status": status_code,
        "success": False,
        "message": message,
        "errors": errors
    }, status=status_code)

# Send email with attachments
def send_email(subject, body, to_emails, from_email=None, html_body=None, attachments=None):
    
    email = EmailMultiAlternatives(
        subject=subject,
        body=body,
        from_email=from_email,
        to=to_emails,
        headers={'X-Requested-With': 'XMLHttpRequest'}

    )

    if attachments:
        for attachment in attachments:
            email.attach(attachment['filename'], attachment['content'], attachment['mimetype'])
    
    if html_body:
        email.attach_alternative(html_body, "text/html")    
    # Send the email
    email.send()

# Get Cloudinary URL
def get_cloudinary_url(file_field):
    if not file_field:
        return None
    url, _ = cloudinary_url(str(file_field), secure=True)
    return url

# Admin image preview
def admin_image_preview(obj, field_name: str, height: int = 25, rounded: bool = True):
    image_field = getattr(obj, field_name, None)
    if not image_field:
        return "-"

    try:
        image_url = image_field.url
    except Exception:
        # fallback for Cloudinary
        image_url, _ = cloudinary_url(str(image_field), secure=True)

    if not image_url:
        return "-"

    style = f"height:{height}px;"
    if rounded:
        style += " border-radius:3px;"

    return format_html('<img src="{}" style="{}" />', image_url, style)

# Admin video preview
def admin_video_preview(obj, field_name):
    field = getattr(obj, field_name, None)
    if not field:
        return "— No Preview —"

    try:
        url = field.url
    except Exception:
        return "— Invalid File —"

    if url.lower().endswith(('.mp4', '.mov', '.webm', '.ogg')):
        return format_html(
            '<video width="320" height="180" controls style="border-radius:8px;">'
            '<source src="{}" type="video/mp4">'
            'Your browser does not support the video tag.'
            '</video>', url
        )
    else:
        return format_html(
            '<img src="{}" width="200" style="border-radius:8px; box-shadow:0 0 4px #aaa;" />', url
        )