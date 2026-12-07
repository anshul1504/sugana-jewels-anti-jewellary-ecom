import csv
import io

from django import forms
from django.contrib import admin, messages
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import path
from django.utils.html import format_html

from content.models import SiteSettings

from .models import (Category, Collection, Product, ProductImage, Review, Sale, StockAdjustment, StockMovement)
from .stock import SIGN, adjust_stock, transfer_stock, validate_change


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1
    fields = ("image", "position", "is_lifestyle")
    readonly_fields = ("is_lifestyle",)


class MovementInline(admin.TabularInline):
    model = StockMovement
    extra = 0
    can_delete = False
    max_num = 0
    fields = ("created_at", "channel", "size", "change", "balance_after", "reason", "note", "user")
    readonly_fields = fields
    ordering = ("-created_at",)
    verbose_name_plural = "Stock history (latest first)"

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "position", "is_active")
    list_editable = ("position", "is_active")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Collection)
class CollectionAdmin(admin.ModelAdmin):
    list_display = ("name", "position", "is_active")
    list_editable = ("position", "is_active")
    prepopulated_fields = {"slug": ("name",)}


class LowStockFilter(admin.SimpleListFilter):
    title = "stock level"
    parameter_name = "stock_level"

    def lookups(self, request, model_admin):
        return [("online_low", "Website: low stock"), ("online_out", "Website: out of stock"),
                ("offline_low", "Store: low stock"), ("offline_out", "Store: nothing on shelf"),
                ("nowhere", "Out everywhere")]

    def queryset(self, request, qs):
        t = SiteSettings.load().low_stock_threshold
        v = self.value()
        if v == "online_low":
            return qs.filter(stock__gt=0, stock__lte=t)
        if v == "online_out":
            return qs.filter(stock=0)
        if v == "offline_low":
            return qs.filter(offline_stock__gt=0, offline_stock__lte=t)
        if v == "offline_out":
            return qs.filter(offline_stock=0)
        if v == "nowhere":
            return qs.filter(stock=0, offline_stock=0)
        return qs


class ProductAdminForm(forms.ModelForm):
    """Stock can be typed straight on the product page; sized products keep their total equal to the sum of the sizes."""

    class Meta:
        model = Product
        fields = "__all__"

    def _clean_sizes(self, name):
        value = self.cleaned_data.get(name) or {}
        if not isinstance(value, dict):
            raise forms.ValidationError('Use this format: {"16": 3, "17": 3, "18": 3}')
        cleaned = {}
        for size, qty in value.items():
            try:
                qty = int(qty)
            except (TypeError, ValueError):
                raise forms.ValidationError(f"Size {size}: the stock must be a whole number.")
            if qty < 0:
                raise forms.ValidationError(f"Size {size}: the stock cannot be negative.")
            cleaned[str(size)] = qty
        return cleaned

    def clean_size_stock(self):
        return self._clean_sizes("size_stock")

    def clean_offline_size_stock(self):
        return self._clean_sizes("offline_size_stock")

    def clean(self):
        data = super().clean()
        if data.get("size_stock"):
            data["stock"] = sum(data["size_stock"].values())
        if data.get("offline_size_stock"):
            data["offline_stock"] = sum(data["offline_size_stock"].values())
        return data


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form = ProductAdminForm
    list_display = ("name", "sku", "category", "price", "mrp", "website_stock", "store_stock", "total", "is_active",
                    "is_featured", "is_bestseller")
    list_editable = ("price", "is_active", "is_featured", "is_bestseller")
    list_filter = (LowStockFilter, "category", "collections", "is_active", "is_featured", "is_bestseller", "is_new",
                   "stone_type")
    search_fields = ("name", "sku")
    prepopulated_fields = {"slug": ("name",)}
    filter_horizontal = ("collections",)
    inlines = [ProductImageInline, MovementInline]
    readonly_fields = ("sold_count",)
    actions = ["mark_active", "mark_inactive", "export_stock_csv"]
    change_list_template = "admin/catalog/product/change_list.html"
    fieldsets = (
        ("Product", {"fields": ("name", "slug", "sku", "category", "collections", "short_description", "description",
                                "care_instructions")}),
        ("Price", {"fields": ("price", "mrp")}),
        ("Details", {"fields": ("material", "stone_type", "plating", "finish_options", "size_options", "weight_grams")}),
        ("Stock (type the new numbers and Save - every change is written to 'Stock history')",
         {"fields": ("stock", "offline_stock", "size_stock", "offline_size_stock", "sold_count")}),
        ("Visibility", {"fields": ("is_active", "is_featured", "is_bestseller", "is_new")}),
    )

    def save_model(self, request, obj, form, change):
        old = Product.objects.filter(pk=obj.pk).first() if change else None
        super().save_model(request, obj, form, change)
        for channel, total_f, size_f in (("online", "stock", "size_stock"), ("offline", "offline_stock", "offline_size_stock")):
            new_sizes = getattr(obj, size_f) or {}
            old_sizes = (getattr(old, size_f) or {}) if old else {}
            if new_sizes or old_sizes:
                moves = [(size, int(new_sizes.get(size, 0)) - int(old_sizes.get(size, 0))) for size in sorted(set(new_sizes) | set(old_sizes))]
            else:
                moves = [("", int(getattr(obj, total_f)) - (int(getattr(old, total_f)) if old else 0))]
            for size, diff in moves:
                if diff:
                    StockMovement.objects.create(
                        product=obj, channel=channel, size=size, change=diff,
                        balance_after=int(new_sizes.get(size, 0)) if size else int(getattr(obj, total_f)),
                        reason="opening" if not old else "correction", note="Edited on the product page", user=request.user)

    @admin.display(description="Website stock", ordering="stock")
    def website_stock(self, obj):
        t = SiteSettings.load().low_stock_threshold
        color = "#a11" if obj.stock == 0 else "#b3541e" if obj.stock <= t else "#2d6a4f"
        return format_html('<b style="color:{}">{}</b>', color, obj.stock)

    @admin.display(description="Store stock", ordering="offline_stock")
    def store_stock(self, obj):
        t = SiteSettings.load().low_stock_threshold
        color = "#999" if obj.offline_stock == 0 else "#b3541e" if obj.offline_stock <= t else "#2d6a4f"
        return format_html('<b style="color:{}">{}</b>', color, obj.offline_stock)

    @admin.display(description="Total")
    def total(self, obj):
        return obj.total_stock

    @admin.action(description="Activate selected products")
    def mark_active(self, request, qs):
        qs.update(is_active=True)

    @admin.action(description="Hide selected products")
    def mark_inactive(self, request, qs):
        qs.update(is_active=False)

    # ---- CSV export / import of stock (one row per product, or per size for rings) ----
    @admin.action(description="Export stock to CSV (website + store)")
    def export_stock_csv(self, request, qs):
        resp = HttpResponse(content_type="text/csv")
        resp["Content-Disposition"] = 'attachment; filename="stock.csv"'
        w = csv.writer(resp)
        w.writerow(["sku", "name", "size", "online_qty", "offline_qty"])
        for p in qs.select_related("category"):
            if p.size_stock:
                for size in p.size_stock:
                    w.writerow([p.sku, p.name, size, int(p.size_stock.get(size, 0)),
                                int((p.offline_size_stock or {}).get(size, 0))])
            else:
                w.writerow([p.sku, p.name, "", p.stock, p.offline_stock])
        return resp

    def get_urls(self):
        return [path("import-stock/", self.admin_site.admin_view(self.import_stock), name="catalog_product_import_stock")] \
            + super().get_urls()

    def import_stock(self, request):
        """Upload a CSV (sku,size,online_qty,offline_qty) to SET stock; every difference is logged."""
        report = None
        if request.method == "POST" and request.FILES.get("file"):
            text = request.FILES["file"].read().decode("utf-8-sig", errors="replace")
            rows = list(csv.DictReader(io.StringIO(text)))
            ok, errors = 0, []
            for n, row in enumerate(rows, start=2):
                sku = (row.get("sku") or "").strip()
                size = (row.get("size") or "").strip()
                product = Product.objects.filter(sku=sku).first()
                if not product:
                    errors.append(f"Row {n}: SKU '{sku}' not found")
                    continue
                try:
                    for channel, col in (("online", "online_qty"), ("offline", "offline_qty")):
                        raw = (row.get(col) or "").strip()
                        if raw == "":
                            continue
                        target = int(raw)
                        from .stock import balance
                        current = balance(product, channel, size if product.size_stock else "")
                        if target != current:
                            adjust_stock(product.pk, channel, target - current, size if product.size_stock else "",
                                         "import", "CSV stock import", request.user)
                    ok += 1
                except (ValueError, TypeError) as exc:
                    errors.append(f"Row {n} ({sku}): {exc}")
            report = {"ok": ok, "errors": errors}
        context = dict(self.admin_site.each_context(request), title="Import stock from CSV", report=report,
                       opts=self.model._meta)
        return render(request, "admin/catalog/product/import_stock.html", context)


class StockAdjustmentForm(forms.ModelForm):
    quantity = forms.IntegerField(label="Quantity (pieces)", help_text="A positive number. The reason decides whether "
                                  "pieces are added or removed. For 'Stock correction' type + or - yourself.")

    class Meta:
        model = StockAdjustment
        fields = ("product", "size", "channel", "reason", "quantity", "note")

    def clean(self):
        data = super().clean()
        product, reason, qty = data.get("product"), data.get("reason"), data.get("quantity")
        if not (product and reason and qty is not None):
            return data
        channel = data.get("channel") or "offline"
        size = (data.get("size") or "").strip()
        if reason in ("transfer_to_online", "transfer_to_offline"):
            src = "offline" if reason == "transfer_to_online" else "online"
            err = validate_change(product, src, size, -abs(qty))
        else:
            if reason == "offline_sale":
                channel = "offline"
            sign = SIGN.get(reason)
            change = abs(qty) * sign if sign else qty
            if qty == 0:
                raise forms.ValidationError("Quantity cannot be zero.")
            err = validate_change(product, channel, size, change)
        if err:
            raise forms.ValidationError(err)
        return data


@admin.register(StockAdjustment)
class StockAdjustmentAdmin(admin.ModelAdmin):
    """Use 'Add' to record an offline sale, a restock, damage or to move pieces between store and website."""
    form = StockAdjustmentForm
    list_display = ("created_at", "product", "channel", "size", "change", "balance_after", "reason", "note", "user")
    list_filter = ("channel", "reason", "created_at")
    search_fields = ("product__name", "product__sku", "note")
    autocomplete_fields = ("product",)
    date_hierarchy = "created_at"

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def log_addition(self, request, obj, message):
        return None       # nothing is saved on the proxy itself; the ledger row is the record

    def save_model(self, request, obj, form, change):
        d = form.cleaned_data
        product, reason, qty = d["product"], d["reason"], d["quantity"]
        size = (d.get("size") or "").strip()
        note = d.get("note", "")
        if reason in ("transfer_to_online", "transfer_to_offline"):
            transfer_stock(product.pk, qty, "online" if reason == "transfer_to_online" else "offline", size, note, request.user)
            messages.success(request, f"Moved {abs(qty)} piece(s) of {product.sku}.")
            return
        channel = "offline" if reason == "offline_sale" else (d.get("channel") or "offline")
        sign = SIGN.get(reason)
        change = abs(qty) * sign if sign else qty
        new = adjust_stock(product.pk, channel, change, size, reason, note, request.user)
        messages.success(request, f"{product.sku}: {channel} stock is now {new}.")

    def response_add(self, request, obj, post_url_continue=None):
        return redirect("admin:catalog_stockadjustment_changelist")

    def get_queryset(self, request):
        return StockMovement.objects.select_related("product", "user").order_by("-created_at")


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("product", "name", "rating", "verified_purchase", "is_approved", "created_at")
    list_editable = ("is_approved",)
    list_filter = ("is_approved", "verified_purchase", "rating")
    readonly_fields = ("verified_purchase",)


@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "offer", "applies", "status_badge", "starts_at", "ends_at", "is_active")
    list_filter = ("kind", "is_active", "scope")
    search_fields = ("name", "tagline")
    prepopulated_fields = {"slug": ("name",)}
    filter_horizontal = ("categories", "collections")
    autocomplete_fields = ("products",)
    actions = ["end_now", "switch_on", "duplicate_sale"]
    fieldsets = (
        ("Sale", {"fields": ("name", "slug", "kind", "badge_text", "tagline", "is_active")}),
        ("Discount", {"fields": ("discount_mode", "value"),
                      "description": "Percentage, flat amount off, or one fixed sale price. Customers also see the "
                                     "crossed-out normal price. Coupons can still be used on top."}),
        ("Applies to", {"fields": ("scope", "categories", "collections", "products"),
                        "description": "Pick what 'Applies to' says and fill only that box."}),
        ("Timing", {"fields": ("starts_at", "ends_at")}),
        ("Display", {"fields": ("show_on_home", "show_countdown", "banner_image", "priority")}),
    )

    @admin.display(description="Offer")
    def offer(self, obj):
        return obj.discount_label

    @admin.display(description="Applies to")
    def applies(self, obj):
        return obj.get_scope_display()

    @admin.display(description="Status")
    def status_badge(self, obj):
        colors = {"Live": "#2d6a4f", "Scheduled": "#b3773e", "Ended": "#888", "Off": "#a11"}
        return format_html('<b style="color:{}">{}</b>', colors.get(obj.status, "#333"), obj.status)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        from .sales import invalidate
        invalidate()

    def delete_model(self, request, obj):
        super().delete_model(request, obj)
        from .sales import invalidate
        invalidate()

    @admin.action(description="End selected sales now")
    def end_now(self, request, qs):
        from django.utils import timezone
        for s in qs:
            s.ends_at = timezone.now()
            s.save()

    @admin.action(description="Switch selected sales on")
    def switch_on(self, request, qs):
        for s in qs:
            s.is_active = True
            s.save()

    @admin.action(description="Duplicate (as inactive copy)")
    def duplicate_sale(self, request, qs):
        from .models import unique_slug
        for s in qs:
            cats, cols, prods = list(s.categories.all()), list(s.collections.all()), list(s.products.all())
            s.pk = None
            s.name = f"{s.name} (copy)"
            s.slug = ""
            s.is_active = False
            s.save()
            s.categories.set(cats)
            s.collections.set(cols)
            s.products.set(prods)
