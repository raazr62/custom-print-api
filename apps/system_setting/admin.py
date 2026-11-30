from django import forms
from django.contrib import admin
from django.utils.html import format_html
from unfold.admin import ModelAdmin
from django.shortcuts import redirect
from django.urls import reverse
from .models import AboutSystem, BankTransferInfo, DynamicPages, SMTPSetting, SocialMedia, SystemColor
@admin.register(AboutSystem)

class AboutSystemAdmin(ModelAdmin):
    list_display = ("id", "name", "title", "email", "copyright", "description",)
    search_fields = ("id", "name", "title", "email", "copyright", "description",)
    list_display_links = ("id", "name", "title", "email", "copyright", "description",)

    def has_add_permission(self, request):
        return False

    # def preview_logo(self, obj):
    #     if obj.logo:
    #         return format_html(f'<img src="{obj.logo.url}" width="50" height="50" />')
    #     return "No Logo"

    # def preview_favicon(self, obj):
    #     if obj.favicon:
    #         return format_html(f'<img src="{obj.favicon.url}" width="50" height="50" />')
    #     return "No Favicon"

@admin.register(DynamicPages)
class DynamicPagesAdmin(ModelAdmin):
    list_display = ("id", "title", "status",)
    search_fields = ("id", "title", "content",)
    list_display_links = ("id", "title", "status",)

@admin.register(SMTPSetting)
class SMTPSettingAdmin(ModelAdmin):
  

    list_display = ("id", "host", "port", "username", "encryption", "sender_name", "sender_email", "is_active",)
    search_fields = ("id", "host", "username", "sender_name", "sender_email",)
    list_display_links = ("id", "host", "username", "sender_name", "sender_email",)

    def has_add_permission(self, request):
        return False
    
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SocialMedia)
class SocialMediaAdmin(ModelAdmin):
    list_display = ("id", "name", "url", "preview_icon",)
    search_fields = ("id", "name", "url", "preview_icon",)
    list_display_links = ("id", "name", "url","preview_icon",)


    def preview_icon(self, obj):
        if obj.icon:
            return format_html(f'<img src="{obj.icon.url}" width="50" height="50" />')
        return "No Icon"
    



class SystemColorForm(forms.ModelForm):
    class Meta:
        model = SystemColor
        fields = '__all__'
        widgets = {
            'code': forms.TextInput(attrs={
                'type': 'color',
                'style': 'width: 670px; height: 100px;'
            })
        }


@admin.register(SystemColor)
class SystemColorAdmin(ModelAdmin):
    form = SystemColorForm
    list_display = ("id", "name", "code", "is_active",)
    search_fields = ("id", "name", "code",)
    list_display_links = ("id", "name", "code",)


@admin.register(BankTransferInfo)
class BankTransferInfoAdmin(ModelAdmin):
    """The bank details customers see for "Instapay / transfer" at checkout."""

    fields = ("bank_name", "account_name", "account_number", "iban", "instapay_address", "updated_at")
    readonly_fields = ("updated_at",)

    def has_add_permission(self, request):
        return not BankTransferInfo.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        # Single record: go straight to its form (or the add form if it doesn't exist yet)
        info = BankTransferInfo.get_solo()
        if info:
            return redirect(reverse("admin:system_setting_banktransferinfo_change", args=[info.pk]))
        return redirect(reverse("admin:system_setting_banktransferinfo_add"))

    def response_change(self, request, obj):
        # Stay on the form after saving (there is no list to go back to)
        if "_continue" not in request.POST and "_addanother" not in request.POST:
            self.message_user(request, "Bank details saved. Checkout shows them right away.")
            return redirect(reverse("admin:system_setting_banktransferinfo_change", args=[obj.pk]))
        return super().response_change(request, obj)

    def response_add(self, request, obj, post_url_continue=None):
        return redirect(reverse("admin:system_setting_banktransferinfo_change", args=[obj.pk]))
