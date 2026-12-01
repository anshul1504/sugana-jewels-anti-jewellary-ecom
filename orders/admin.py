from django.contrib import admin, messages

from . import razorpay_client as rz
from .models import Coupon, DamageClaim, Order, OrderItem, SavedCart
from .services import restock_order


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("product", "name", "sku", "finish", "size", "price", "quantity")
    can_delete = False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("number", "full_name", "phone", "total", "gift", "payment_method", "is_paid", "status", "created_at")
    list_editable = ("status", "is_paid")
    list_filter = ("status", "payment_method", "is_paid", "is_gift", "created_at")
    search_fields = ("number", "full_name", "email", "phone")

    @admin.display(description="Gift", boolean=True, ordering="is_gift")
    def gift(self, obj):
        return obj.is_gift

    readonly_fields = ("number", "user", "subtotal", "discount", "shipping", "total", "coupon_code", "created_at",
                       "razorpay_order_id", "payment_reference", "paid_at", "refund_id")
    inlines = [OrderItemInline]
    date_hierarchy = "created_at"
    actions = ["mark_confirmed", "mark_shipped", "mark_delivered", "refund_via_razorpay", "export_csv"]

    @admin.action(description="Mark as Confirmed")
    def mark_confirmed(self, request, qs):
        qs.update(status="confirmed")

    @admin.action(description="Mark as Shipped")
    def mark_shipped(self, request, qs):
        qs.update(status="shipped")

    @admin.action(description="Mark as Delivered")
    def mark_delivered(self, request, qs):
        for o in qs:
            o.status = "delivered"
            o.save()                   # save() (not update) so the customer gets the status email

    @admin.action(description="Export selected orders to CSV")
    def export_csv(self, request, qs):
        import csv
        from django.http import HttpResponse
        resp = HttpResponse(content_type="text/csv")
        resp["Content-Disposition"] = 'attachment; filename="orders.csv"'
        w = csv.writer(resp)
        w.writerow(["Order", "Date", "Name", "Phone", "Email", "Address", "City", "State", "Pincode", "Items", "Total",
                    "Payment", "Paid", "Status", "Courier", "Tracking"])
        for o in qs.prefetch_related("items"):
            items = "; ".join(f"{i.name} x{i.quantity}" + (f" ({i.size})" if i.size else "") for i in o.items.all())
            w.writerow([o.number, o.created_at.strftime("%Y-%m-%d %H:%M"), o.full_name, o.phone, o.email,
                        f"{o.line1} {o.line2}".strip(), o.city, o.state, o.pincode, items, o.total,
                        o.get_payment_method_display(), "Yes" if o.is_paid else "No", o.get_status_display(),
                        o.courier, o.tracking_number])
        return resp

    @admin.action(description="Refund full amount via Razorpay")
    def refund_via_razorpay(self, request, qs):
        for o in qs:
            if o.payment_method != "razorpay" or not o.is_paid or not o.payment_reference:
                self.message_user(request, f"{o.number}: not a paid Razorpay order - nothing refunded.", messages.WARNING)
                continue
            if o.refund_id:
                self.message_user(request, f"{o.number}: already refunded ({o.refund_id}).", messages.WARNING)
                continue
            try:
                result = rz.refund(o.payment_reference, note=f"Refund for order {o.number}")
            except rz.RazorpayError as exc:
                self.message_user(request, f"{o.number}: refund failed - {exc}", messages.ERROR)
                continue
            was_open = o.status in ("pending", "confirmed", "packed")
            if was_open:
                restock_order(o)       # not shipped yet: the piece goes back on the shelf
            o.refund_id = result.get("id", "")
            o.status = "returned" if o.status == "delivered" else "cancelled"
            o.admin_note = (o.admin_note + "\n" if o.admin_note else "") + f"Refunded via Razorpay ({o.refund_id})."
            o.save()
            self.message_user(request, f"{o.number}: refund {o.refund_id} created.", messages.SUCCESS)


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = ("code", "discount_type", "value", "min_order", "used_count", "usage_limit",
                    "per_customer_limit", "is_public", "is_active")
    list_editable = ("is_active", "is_public")
    search_fields = ("code", "description")


@admin.register(SavedCart)
class SavedCartAdmin(admin.ModelAdmin):
    list_display = ("user", "updated_at")
    readonly_fields = ("user", "data", "updated_at")


@admin.register(DamageClaim)
class DamageClaimAdmin(admin.ModelAdmin):
    list_display = ("id", "order", "items", "status", "resolution", "created_at", "resolved_at")
    list_filter = ("status", "resolution", "created_at")
    search_fields = ("order__number", "order__full_name", "order__phone", "items")
    list_editable = ("status",)
    readonly_fields = ("order", "user", "items", "description", "evidence_link", "photo_link", "created_at", "resolved_at")
    fields = ("order", "user", "items", "description", "evidence_link", "photo_link", "status", "resolution", "refund_amount",
              "replacement_courier", "replacement_tracking", "admin_response", "created_at", "resolved_at")
    actions = ["approve_refund", "approve_replacement", "refund_via_razorpay", "mark_replacement_shipped", "reject", "mark_refunded"]

    @admin.display(description="Unboxing video / photo")
    def evidence_link(self, obj):
        from django.utils.html import format_html
        return format_html('<a href="{}" target="_blank">Open file</a>', obj.evidence.url) if obj.evidence else "-"

    @admin.display(description="Extra photo")
    def photo_link(self, obj):
        from django.utils.html import format_html
        return format_html('<a href="{}" target="_blank">Open photo</a>', obj.extra_photo.url) if obj.extra_photo else "-"

    def _set(self, qs, status):
        for c in qs:
            c.status = status
            c.save()          # save() so the customer gets the email

    @admin.action(description="Approve - customer gets a REFUND")
    def approve_refund(self, request, qs):
        for c in qs:
            c.resolution = "refund"
            c.status = "approved"
            c.save()

    @admin.action(description="Approve - customer gets a REPLACEMENT")
    def approve_replacement(self, request, qs):
        for c in qs:
            c.resolution = "replacement"
            c.status = "approved"
            c.save()

    @admin.action(description="Refund now via Razorpay (uses the refund amount, or the full order)")
    def refund_via_razorpay(self, request, qs):
        from .services import refund_order
        for c in qs:
            if c.status == "refunded":
                self.message_user(request, f"Claim #{c.pk}: already refunded.", messages.WARNING)
                continue
            ok, info = refund_order(c.order, amount=c.refund_amount, note=f"Damage claim #{c.pk} for order {c.order.number}")
            if not ok:
                self.message_user(request, f"Claim #{c.pk}: refund failed - {info}", messages.ERROR)
                continue
            c.resolution = "refund"
            c.status = "refunded"
            c.save()
            self.message_user(request, f"Claim #{c.pk}: refund {info} created and the customer was emailed.", messages.SUCCESS)

    @admin.action(description="Mark replacement as shipped (fill courier + tracking first)")
    def mark_replacement_shipped(self, request, qs):
        for c in qs:
            if not c.replacement_tracking:
                self.message_user(request, f"Claim #{c.pk}: enter the courier and tracking number first.", messages.WARNING)
                continue
            c.resolution = "replacement"
            c.status = "replacement_shipped"
            c.save()

    @admin.action(description="Reject claim")
    def reject(self, request, qs):
        self._set(qs, "rejected")

    @admin.action(description="Mark as refunded (you already refunded it manually)")
    def mark_refunded(self, request, qs):
        for c in qs:
            c.resolution = "refund"
            c.status = "refunded"
            c.save()
