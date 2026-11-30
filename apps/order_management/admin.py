import json
from django.contrib import admin, messages
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from unfold.admin import ModelAdmin, TabularInline
from apps.payment_management.models import Transaction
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
        # Values come from the customer: format_html escapes them (and keeps the JSON braces literal)
        parts = []
        if obj.size:
            parts.append(format_html("<strong>Size:</strong> {}", obj.size))
        if obj.measurements:
            try:
                m_str = json.dumps(obj.measurements, indent=2)
                parts.append(format_html("<strong>Measurements:</strong> <pre style='margin:0; font-size:11px;'>{}</pre>", m_str))
            except Exception:
                parts.append(format_html("<strong>Measurements:</strong> {}", obj.measurements))
        return mark_safe("<br>".join(parts)) if parts else "-"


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
        # Values come from the customer: format_html escapes them (and keeps the JSON braces literal)
        parts = []
        if obj.size:
            parts.append(format_html("<strong>Size:</strong> {}", obj.size))
        if obj.measurements:
            try:
                m_str = json.dumps(obj.measurements, indent=2)
                parts.append(format_html("<strong>Measurements:</strong> <pre style='margin:0; font-size:11px;'>{}</pre>", m_str))
            except Exception:
                parts.append(format_html("<strong>Measurements:</strong> {}", obj.measurements))
        return mark_safe("<br>".join(parts)) if parts else "-"

    @admin.display(description='Subtotal')
    def subtotal_display(self, obj):
        if obj.price is None:  # the blank "add another" row
            return "-"
        return f"{obj.subtotal:.2f} EGP"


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


class PaymentInline(TabularInline):
    """Payments for the order, with the InstaPay transfer proof the customer sent."""
    model = Transaction
    extra = 0
    can_delete = False
    fields = ('transaction_id', 'payment_gateway', 'status', 'amount', 'transfer_reference', 'screenshot', 'created_at')
    readonly_fields = fields
    verbose_name = 'Payment'
    verbose_name_plural = 'Payments'

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description='Screenshot')
    def screenshot(self, obj):
        if obj.transfer_screenshot:
            return format_html(
                '<a href="{0}" target="_blank" rel="noopener"><img src="{0}" style="max-height:120px;border-radius:6px;border:1px solid #ddd" /></a>',
                obj.transfer_screenshot.url,
            )
        return "-"


def pending_transfers(order):
    return order.transactions.filter(payment_gateway='instapay', status='pending')


@admin.register(Order)
class OrderAdmin(ModelAdmin):
    list_display = (
        'order_number',
        'user',
        'status',
        'payment_method',
        'payment_check',
        'shipping_region',
        'total_price_display',
        'created_at',
        'updated_at'
    )
    list_filter = ('status', 'payment_method', 'shipping_region', 'created_at')
    actions = ('confirm_transfer',)
    search_fields = ('order_number', 'user__email', 'user__username', 'shipping_address')
    list_editable = ('status',)
    inlines = [PaymentInline, OrderStatusHistoryInline, OrderItemInline]
    # Shipping is fixed when the order is placed (from the region's rate); the total includes it.
    readonly_fields = ('order_number', 'payment_method', 'shipping_region', 'shipping_fee', 'created_at', 'updated_at')

    def save_model(self, request, obj, form, change):
        # Status rules are checked in Order.clean(); here we only record who made the change.
        previous = obj._loaded_status
        obj._changed_by = request.user
        super().save_model(request, obj, form, change)
        # Keep the InstaPay proof in step with what the admin decided
        if previous == Order.Status.PENDING_PAYMENT and obj.status == Order.Status.PROCESSING:
            for trx in pending_transfers(obj):
                trx.mark_successful(changed_by=request.user)
        elif obj.status == Order.Status.CANCELLED:
            for trx in pending_transfers(obj):
                trx.mark_failed()

    @admin.display(description='Payment check')
    def payment_check(self, obj):
        """Orders whose InstaPay transfer the admin still has to check."""
        if obj.status == Order.Status.PENDING_PAYMENT and obj.payment_method == Order.PaymentMethod.INSTAPAY:
            if pending_transfers(obj).exists():
                return format_html('<span style="color:#b45309;font-weight:600">{}</span>', "Transfer to check")
            return "No proof"
        return "-"

    @admin.action(description="Confirm InstaPay transfer received (-> Processing)")
    def confirm_transfer(self, request, queryset):
        done = 0
        for order in queryset.filter(status=Order.Status.PENDING_PAYMENT):
            transfers = list(pending_transfers(order))
            for trx in transfers:
                trx.mark_successful(changed_by=request.user, note=f"InstaPay transfer confirmed by {request.user}")
            done += bool(transfers)
        skipped = queryset.count() - done
        self.message_user(request, f"{done} order(s) moved to Processing." + (f" {skipped} skipped (no transfer waiting for a check)." if skipped else ""),
                          messages.SUCCESS if done else messages.WARNING)

    @admin.display(description='Total Price')
    def total_price_display(self, obj):
        return f"{obj.total_price:.2f} EGP"


@admin.register(ShippingRate)
class ShippingRateAdmin(ModelAdmin):
    """Delivery charge per region. Checkout adds it to the order total (and so to the Paymob payment)."""
    list_display = ("region", "price", "is_active", "updated_at")
    list_editable = ("price", "is_active")
    readonly_fields = ("updated_at",)
