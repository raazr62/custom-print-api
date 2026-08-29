import json
from django.contrib import admin
from django.utils.html import format_html
from unfold.admin import ModelAdmin
from .models import Transaction


@admin.register(Transaction)
class TransactionAdmin(ModelAdmin):
    list_display = (
        'transaction_id',
        'order_link',
        'user',
        'amount_display',
        'payment_gateway',
        'status_badge',
        'created_at'
    )
    list_filter = ('status', 'payment_gateway', 'currency', 'created_at')
    search_fields = ('transaction_id', 'order__order_number', 'user__email', 'user__username')
    readonly_fields = ('transaction_id', 'created_at', 'updated_at', 'formatted_gateway_response')
    fields = (
        'transaction_id',
        'order',
        'user',
        'amount',
        'currency',
        'payment_gateway',
        'status',
        'formatted_gateway_response',
        'created_at',
        'updated_at'
    )

    @admin.display(description='Order')
    def order_link(self, obj):
        if obj.order:
            return f"Order #{obj.order.order_number}"
        return "-"

    @admin.display(description='Amount')
    def amount_display(self, obj):
        return f"{obj.amount} {obj.currency}"

    @admin.display(description='Status')
    def status_badge(self, obj):
        color_map = {
            'successful': '#28a745',
            'pending': '#ffc107',
            'initiated': '#17a2b8',
            'failed': '#dc3545',
            'refunded': '#6c757d',
        }
        color = color_map.get(obj.status, '#333')
        return format_html(
            '<span style="background-color: {}; color: #fff; padding: 3px 10px; border-radius: 12px; font-weight: 600; font-size: 11px;">{}</span>',
            color,
            obj.status.upper()
        )

    @admin.display(description='Gateway Response JSON')
    def formatted_gateway_response(self, obj):
        if obj.gateway_response:
            try:
                formatted = json.dumps(obj.gateway_response, indent=2)
                return format_html('<pre style="background: #1e1e1e; color: #4ec9b0; padding: 10px; border-radius: 6px; font-size: 12px;">{}</pre>', formatted)
            except Exception:
                return str(obj.gateway_response)
        return "-"
