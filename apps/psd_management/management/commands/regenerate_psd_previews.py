from django.core.management.base import BaseCommand
from PIL import Image

from apps.psd_management.models import ProductPSD
from apps.psd_management.tasks import generate_psd_preview_task


def is_blank(image_field):
    """True when the saved public preview is missing or fully transparent."""
    if not image_field:
        return True
    try:
        with image_field.open("rb") as f, Image.open(f) as image:
            return image.mode in ("RGBA", "LA") and image.getextrema()[-1][1] == 0
    except Exception:
        return True


class Command(BaseCommand):
    help = "Regenerate PSD preview images. By default only those whose public preview is blank or missing."

    def add_arguments(self, parser):
        parser.add_argument("psd_ids", nargs="*", type=int, help="Only these PSD ids")
        parser.add_argument("--all", action="store_true", help="Regenerate every PSD, not only blank ones")
        parser.add_argument("--dry-run", action="store_true", help="List what would be regenerated")

    def handle(self, *args, psd_ids, all, dry_run, **options):
        psds = ProductPSD.objects.exclude(psd_file="").order_by("id")
        if psd_ids:
            psds = psds.filter(id__in=psd_ids)
        todo = [p for p in psds if all or psd_ids or is_blank(p.public_preview_image)]
        for psd in todo:
            if dry_run:
                self.stdout.write(f"would regenerate {psd.id} (product {psd.product_id}, {psd.psd_file.name})")
                continue
            result = generate_psd_preview_task(psd.id)  # runs here, not through Celery
            psd.refresh_from_db()
            state = "blank" if is_blank(psd.public_preview_image) else "ok"
            self.stdout.write(f"{psd.id} (product {psd.product_id}): {result}, preview {state}")
        self.stdout.write(self.style.SUCCESS(f"{len(todo)} PSD(s) {'to regenerate' if dry_run else 'regenerated'}."))
