import json
from django.contrib import admin
from django.utils.html import format_html
from unfold.admin import ModelAdmin, TabularInline
from .models import Cart, CartItem, Order, OrderItem, OrderStatusHistory, ShippingRate


def render_image_badge(url, label, border_color="#007bff"):
    if not url:
        return ""
    return (
        f'<div style="display:inline-block; margin: 4px; text-align: center;">'
        f'<div style="font-size:11px; font-weight:600; color:#555; margin-bottom:2px;">{label}</div>'
        f'<a href="{url}" target="_blank">'
        f'<img src="{url}" style="height: 90px; width: 110px; object-fit: contain; border-radius: 6px; border: 2px solid {border_color}; background:#fff;" />'
        f'</a>'
        f'</div>'
    )


class CartItemInline(TabularInline):
    model = CartItem
    extra = 0
    readonly_fields = ('user_images_preview', 'generated_mockups_preview', 'specifications_display', 'created_at')
    fields = (
        'product',
        'quantity',
        'size',
        'price',
        'specifications_display',
        'user_images_preview',
        'generated_mockups_preview',
        'custom_details'
    )

    @admin.display(description='User Provided Images')
    def user_images_preview(self, obj):
        html = ""
        if obj.user_front_image:
            html += render_image_badge(obj.user_front_image.url, "User Front", "#28a745")
        if obj.user_back_image:
            html += render_image_badge(obj.user_back_image.url, "User Back", "#28a745")
        return format_html(html) if html else "-"

    @admin.display(description='Generated Mockups')
    def generated_mockups_preview(self, obj):
        html = ""
        if obj.customized_front_image:
            html += render_image_badge(obj.customized_front_image.url, "Mockup Front", "#007bff")
        if obj.customized_back_image:
            html += render_image_badge(obj.customized_back_image.url, "Mockup Back", "#007bff")
        if obj.customized_image and not obj.customized_front_image:
            html += render_image_badge(obj.customized_image.url, "Mockup Main", "#007bff")

        if isinstance(obj.generated_images, list):
            for idx, img_url in enumerate(obj.generated_images, start=1):
                if isinstance(img_url, str) and img_url:
                    html += render_image_badge(img_url, f"Mockup #{idx}", "#17a2b8")

        return format_html(html) if html else "-"

    @admin.display(description='Size & Measurements')
    def specifications_display(self, obj):
        parts = []
        if obj.size:
            parts.append(f"<strong>Size:</strong> {obj.size}")
        if obj.measurements:
            try:
                m_str = json.dumps(obj.measurements, indent=2)
                parts.append(f"<strong>Measurements:</strong> <pre style='margin:0; font-size:11px;'>{m_str}</pre>")
            except Exception:
                parts.append(f"<strong>Measurements:</strong> {obj.measurements}")
        return format_html("<br>".join(parts)) if parts else "-"


@admin.register(Cart)
class CartAdmin(ModelAdmin):
    list_display = ('id', 'user', 'session_key', 'total_price_display', 'created_at', 'updated_at')
    list_filter = ('created_at',)
    search_fields = ('user__email', 'user__username', 'session_key')
    inlines = [CartItemInline]

    @admin.display(description='Total Price')
    def total_price_display(self, obj):
        return f"${obj.total_price:.2f}"


class OrderItemInline(TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('user_images_preview', 'generated_mockups_preview', 'specifications_display', 'subtotal_display', 'created_at')
    fields = (
        'product',
        'product_name',
        'quantity',
        'size',
        'price',
        'subtotal_display',
        'specifications_display',
        'user_images_preview',
        'generated_mockups_preview',
        'custom_details'
    )

    @admin.display(description='User Provided Images (Front & Back)')
    def user_images_preview(self, obj):
        html = ""
        if obj.user_front_image:
            html += render_image_badge(obj.user_front_image.url, "User Front", "#28a745")
        if obj.user_back_image:
            html += render_image_badge(obj.user_back_image.url, "User Back", "#28a745")
        return format_html(html) if html else "-"

    @admin.display(description='Generated Mockup Previews')
    def generated_mockups_preview(self, obj):
        html = ""
        if obj.customized_front_image:
            html += render_image_badge(obj.customized_front_image.url, "Mockup Front", "#007bff")
        if obj.customized_back_image:
            html += render_image_badge(obj.customized_back_image.url, "Mockup Back", "#007bff")
        if obj.customized_image and not obj.customized_front_image:
            html += render_image_badge(obj.customized_image.url, "Mockup Main", "#007bff")

        if isinstance(obj.generated_images, list):
            for idx, img_url in enumerate(obj.generated_images, start=1):
                if isinstance(img_url, str) and img_url:
                    html += render_image_badge(img_url, f"Mockup #{idx}", "#17a2b8")

        return format_html(html) if html else "-"

    @admin.display(description='Size & Measurements')
    def specifications_display(self, obj):
        parts = []
        if obj.size:
            parts.append(f"<strong>Size:</strong> {obj.size}")
        if obj.measurements:
            try:
                m_str = json.dumps(obj.measurements, indent=2)
                parts.append(f"<strong>Measurements:</strong> <pre style='margin:0; font-size:11px;'>{m_str}</pre>")
            except Exception:
                parts.append(f"<strong>Measurements:</strong> {obj.measurements}")
        return format_html("<br>".join(parts)) if parts else "-"

    @admin.display(description='Subtotal')
    def subtotal_display(self, obj):
        return f"${obj.subtotal:.2f}"


class OrderStatusHistoryInline(TabularInline):
    """Read-only log of every status the order went through."""
    model = OrderStatusHistory
    extra = 0
    can_delete = False
    fields = ('status', 'created_at', 'changed_by', 'note')
    readonly_fields = fields
    verbose_name_plural = 'Status timeline'

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(ModelAdmin):
    list_display = (
        'order_number',
        'user',
        'status',
        'shipping_region',
        'total_price_display',
        'created_at',
        'updated_at'
    )
    list_filter = ('status', 'shipping_region', 'created_at')
    search_fields = ('order_number', 'user__email', 'user__username', 'shipping_address')
    list_editable = ('status',)
    inlines = [OrderStatusHistoryInline, OrderItemInline]
    # Shipping is fixed when the order is placed (from the region's rate); the total includes it.
    readonly_fields = ('order_number', 'shipping_region', 'shipping_fee', 'created_at', 'updated_at')

    def save_model(self, request, obj, form, change):
        # Status rules are checked in Order.clean(); here we only record who made the change.
        obj._changed_by = request.user
        super().save_model(request, obj, form, change)

    @admin.display(description='Total Price')
    def total_price_display(self, obj):
        return f"${obj.total_price:.2f}"


@admin.register(ShippingRate)
class ShippingRateAdmin(ModelAdmin):
    """Delivery charge per region. Checkout adds it to the order total (and so to the Paymob payment)."""
    list_display = ("region", "price", "is_active", "updated_at")
    list_editable = ("price", "is_active")
    readonly_fields = ("updated_at",)
