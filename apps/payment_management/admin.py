import json
from django.contrib import admin, messages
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
        'proof',
        'created_at'
    )
    actions = ('confirm_transfer', 'reject_transfer')
    list_filter = ('status', 'payment_gateway', 'currency', 'created_at')
    search_fields = ('transaction_id', 'order__order_number', 'user__email', 'user__username')
    readonly_fields = ('transaction_id', 'gateway_order_id', 'screenshot_preview', 'created_at', 'updated_at', 'formatted_gateway_response')
    fields = (
        'transaction_id',
        'order',
        'user',
        'amount',
        'currency',
        'payment_gateway',
        'status',
        'transfer_reference',
        'transfer_screenshot',
        'screenshot_preview',
        'gateway_order_id',
        'formatted_gateway_response',
        'created_at',
        'updated_at'
    )

    @admin.display(description='Transfer proof')
    def proof(self, obj):
        if obj.payment_gateway != 'instapay':
            return "-"
        parts = []
        if obj.transfer_reference:
            parts.append(format_html("No. <b>{}</b>", obj.transfer_reference))
        if obj.transfer_screenshot:
            parts.append(format_html('<a href="{}" target="_blank" rel="noopener">Screenshot</a>', obj.transfer_screenshot.url))
        return format_html(" · ".join(["{}"] * len(parts)), *parts) if parts else "-"

    @admin.display(description='Screenshot')
    def screenshot_preview(self, obj):
        if obj.transfer_screenshot:
            return format_html(
                '<a href="{0}" target="_blank" rel="noopener"><img src="{0}" style="max-width:360px;max-height:480px;border-radius:8px;border:1px solid #ddd" /></a>',
                obj.transfer_screenshot.url,
            )
        return "-"

    @admin.action(description="Confirm transfer received (order -> Processing)")
    def confirm_transfer(self, request, queryset):
        done = 0
        for trx in queryset.filter(payment_gateway='instapay', status='pending'):
            trx.mark_successful(changed_by=request.user, note=f"InstaPay transfer confirmed by {request.user}")
            done += 1
        skipped = queryset.count() - done
        self.message_user(request, f"{done} transfer(s) confirmed." + (f" {skipped} skipped (not a pending InstaPay transfer)." if skipped else ""),
                          messages.SUCCESS if done else messages.WARNING)

    @admin.action(description="Reject transfer (payment not received)")
    def reject_transfer(self, request, queryset):
        done = 0
        for trx in queryset.filter(payment_gateway='instapay', status='pending'):
            trx.mark_failed()
            done += 1
        self.message_user(request, f"{done} transfer(s) rejected. The orders stay 'Awaiting payment'.",
                          messages.SUCCESS if done else messages.WARNING)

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
