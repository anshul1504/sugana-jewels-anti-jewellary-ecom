from django.contrib import admin

from .models import FAQ, BlogPost, ContactMessage, SiteSettings, Subscriber, Testimonial


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(BlogPost)
class BlogPostAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "is_published", "published_at")
    prepopulated_fields = {"slug": ("title",)}


admin.site.register(Testimonial)
admin.site.register(FAQ)
admin.site.register(Subscriber)


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ("name", "topic", "order_number", "email", "phone", "is_read", "created_at")
    list_editable = ("is_read",)
    list_filter = ("topic", "is_read", "created_at")
    search_fields = ("name", "email", "phone", "order_number", "message")
    readonly_fields = ("created_at",)


# ---- the shop owner dashboard on the admin home page ----
from .dashboard import dashboard_metrics  # noqa: E402

_original_index = admin.site.index


def _index_with_dashboard(request, extra_context=None):
    extra_context = dict(extra_context or {}, dash=dashboard_metrics())
    return _original_index(request, extra_context)


admin.site.index = _index_with_dashboard
admin.site.index_template = "admin/dashboard_index.html"
