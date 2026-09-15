from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import ProductPSD
from apps.psd_management.tasks import extract_psd_mesh_task, generate_psd_preview_task

@receiver(post_save, sender=ProductPSD)
def trigger_mesh_extraction(sender, instance, created, **kwargs):
    if not instance.psd_file:
        return

    # Admin inlines often save multiple objects inside a single DB transaction.
    # If we enqueue Celery immediately, the worker may not see the row yet,
    # resulting in only the last/none being extracted. Enqueue after commit.
    if created or instance.mesh_json is None:
        transaction.on_commit(
            lambda psd_id=instance.id: extract_psd_mesh_task.delay(psd_id)
        )

    if created or not instance.preview_image or not instance.public_preview_image:
        transaction.on_commit(
            lambda psd_id=instance.id: generate_psd_preview_task.delay(psd_id)
        )