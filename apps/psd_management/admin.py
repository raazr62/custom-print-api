from django.contrib import admin
from django.db import models
from django.forms.widgets import ClearableFileInput
from django.utils.html import format_html
from django.utils.text import Truncator
from unfold.admin import ModelAdmin, TabularInline
from .models import Product, ProductPSD
from django import forms
import json
from apps.utils.helpers import admin_image_preview


# PSD Uploader admin form
class ProductPSDAdminForm(forms.ModelForm):
    class Meta:
        model = ProductPSD
        fields = [
            'psd_file'
        ]

        widgets = {
            'psd_file': forms.FileInput(
                attrs={
                    'accept': '.psd'
                }
            )
        }

class DjangoDefaultClearableFileInput(ClearableFileInput):
    template_name = "django/forms/widgets/clearable_file_input.html"

# PSD file
class ProductPSDInline(TabularInline):
    form = ProductPSDAdminForm
    model = ProductPSD
    extra = 0

    fields = (
        'psd_name',
        'psd_file',
        'psd_type',
        'order',
        'mesh_json_preview',
        'psd_preview_preview',
        'uploaded_at',
    )

    readonly_fields = ('psd_preview_preview', 'mesh_json_preview', 'uploaded_at', 'updated_at')

    # psd preview
    @admin.display(description='PSD preview')
    def psd_preview_preview(self, obj):
        if not obj or not getattr(obj, 'preview_image', None):
            return '-'

        try:
            url = obj.preview_image.url
        except Exception:
            return '-'

        return format_html(
            '<img src="{}" style="max-height: 100px; max-width: 140px; object-fit: contain;" />',
            url,
        )

    # mesh json preview
    @admin.display(description='Mesh json')
    def mesh_json_preview(self, obj):
        if not obj or not getattr(obj, 'mesh_json', None):
            return '-'

        try:
            value = json.dumps(obj.mesh_json, ensure_ascii=False, separators=(",", ":"))
        except TypeError:
            value = str(obj.mesh_json)

        short_value = Truncator(value).chars(50)
        return format_html(
            '<span class="block max-w-sm truncate" title="{}">{}</span>',
            value,
            short_value,
        )

@admin.register(Product)
class ProductAdmin(ModelAdmin):
    list_display = ('id', 'name', 'thumbnail_Preview', 'price', 'is_top_selling', 'order', 'updated_at')
    list_display_links = ('id', 'name')
    list_editable = ('is_top_selling', 'order')
    list_filter = ('is_top_selling', 'category')
    search_fields = ('id', 'name',)
    inlines = [ProductPSDInline]

    formfield_overrides = {
        models.ImageField: {'widget': DjangoDefaultClearableFileInput},
    }

    class Media:
        js = ('admin/js/product_thumbnail_preview.js',)

    def thumbnail_Preview(self, obj):
        return admin_image_preview(obj, 'thumbnail', height=70, rounded=False)

