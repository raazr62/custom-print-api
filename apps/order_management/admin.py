from django.contrib import admin
from django.utils.html import format_html
from unfold.admin import ModelAdmin, TabularInline
from .models import Cart, CartItem, Order, OrderItem


class CartItemInline(TabularInline):
    model = CartItem
    extra = 0
    readonly_fields = ('customized_image_preview', 'created_at')
    fields = ('product', 'quantity', 'price', 'customized_image', 'customized_image_preview', 'custom_details')

    @admin.display(description='Customized Image Preview')
    def customized_image_preview(self, obj):
        if obj.customized_image:
            return format_html(
                '<a href="{0}" target="_blank">'
                '<img src="{0}" style="max-height: 100px; max-width: 140px; object-fit: contain; border-radius: 6px; border: 1px solid #ccc;" />'
                '</a>',
                obj.customized_image.url
            )
        return "-"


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
    readonly_fields = ('customized_image_preview', 'subtotal_display', 'created_at')
    fields = (
        'product',
        'product_name',
        'quantity',
        'price',
        'subtotal_display',
        'customized_image',
        'customized_image_preview',
        'custom_details'
    )

    @admin.display(description='Customized Image Preview')
    def customized_image_preview(self, obj):
        if obj.customized_image:
            return format_html(
                '<a href="{0}" target="_blank">'
                '<img src="{0}" style="max-height: 120px; max-width: 160px; object-fit: contain; border-radius: 6px; border: 1px solid #007bff;" />'
                '</a>',
                obj.customized_image.url
            )
        return "-"

    @admin.display(description='Subtotal')
    def subtotal_display(self, obj):
        return f"${obj.subtotal:.2f}"


@admin.register(Order)
class OrderAdmin(ModelAdmin):
    list_display = (
        'order_number',
        'user',
        'status',
        'total_price_display',
        'created_at',
        'updated_at'
    )
    list_filter = ('status', 'created_at')
    search_fields = ('order_number', 'user__email', 'user__username', 'shipping_address')
    list_editable = ('status',)
    inlines = [OrderItemInline]
    readonly_fields = ('order_number', 'created_at', 'updated_at')

    @admin.display(description='Total Price')
    def total_price_display(self, obj):
        return f"${obj.total_price:.2f}"
