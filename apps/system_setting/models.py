from django.db import models

# Create your models here.

class AboutSystem(models.Model):
    name = models.CharField(max_length=255)
    title = models.CharField(max_length=255)
    email = models.EmailField()
    copyright = models.CharField(max_length=255)
    logo = models.ImageField(upload_to='about_system/logo/', blank=True, null=True)
    favicon = models.ImageField(upload_to='about_system/favicon/', blank=True, null=True)
    description = models.TextField()

    def __str__(self):
        return self.title

    def get_absolute_logo_url(self):
        if self.logo:
            return self.logo.url
        return ""

class DynamicPages(models.Model):
    title = models.CharField(max_length=255)
    content = models.TextField()
    status = models.BooleanField(default=True)

    def __str__(self):
        return self.title

class SMTPSetting(models.Model):
    ENCRYPTION_CHOICES = [
        ('none', 'None'),
        ('tls', 'TLS'),
        ('ssl', 'SSL'),
    ]

    host = models.CharField(max_length=255)
    port = models.PositiveIntegerField()
    username = models.EmailField()
    password = models.CharField(max_length=255)
    encryption = models.CharField(max_length=10, choices=ENCRYPTION_CHOICES, default='tls')
    sender_name = models.CharField(max_length=255, blank=True, null=True)
    sender_email = models.EmailField()
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.host} ({self.sender_email})"
    
    def get_email_backend_settings(self):
        return {
            'EMAIL_HOST': self.host,
            'EMAIL_PORT': self.port,
            'EMAIL_HOST_USER': self.username,
            'EMAIL_HOST_PASSWORD': self.password,
            'EMAIL_USE_TLS': self.encryption == 'tls',
            'EMAIL_USE_SSL': self.encryption == 'ssl',
        }


class SocialMedia(models.Model):
    name = models.CharField(max_length=255)
    url = models.URLField()
    icon = models.ImageField(upload_to='about_system/social_media/', blank=True, null=True)


class SystemColor(models.Model):
    name = models.CharField(max_length=255)
    code = models.CharField(max_length=7)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class BankTransferInfo(models.Model):
    """
    Bank details shown at checkout for "Instapay / transfer" payments.
    A single record: the admin edits it, the checkout reads it from /api/bank-info/.
    """

    bank_name = models.CharField(max_length=100, help_text="e.g. QNB")
    account_name = models.CharField(max_length=150, help_text="Name on the account")
    account_number = models.CharField(max_length=50)
    iban = models.CharField("IBAN", max_length=50, blank=True, help_text="Optional")
    instapay_address = models.CharField(
        "InstaPay address", max_length=100, blank=True, help_text="Optional, e.g. giftkhana@instapay"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Bank transfer info"
        verbose_name_plural = "Bank transfer info"

    def save(self, *args, **kwargs):
        self.pk = 1  # only one record
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        return cls.objects.filter(pk=1).first()

    def __str__(self):
        return f"{self.bank_name} - {self.account_number}"
