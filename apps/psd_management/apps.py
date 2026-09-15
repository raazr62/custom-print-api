from django.apps import AppConfig


class PsdManagementConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.psd_management'

    def ready(self):
        import apps.psd_management.signals
