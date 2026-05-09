from django.apps import AppConfig


class PsdManagerConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.psd_manager'

    def ready(self):
        import apps.psd_manager.signals
