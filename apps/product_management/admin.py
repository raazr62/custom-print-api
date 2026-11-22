from django import forms
from django.contrib import admin, messages
from django.db import models
from django.db.models import Count, Max
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.urls import path, reverse
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from apps.psd_management.models import Product
from unfold.admin import ModelAdmin, TabularInline
from .models import ProductCategory, ProductImage, Wishlist
from apps.utils.helpers import admin_image_preview


class MultipleFileInput(forms.FileInput):
    def __init__(self, attrs=None):
        attrs_copy = dict(attrs or {})
        attrs_copy.pop("multiple", None)
        super().__init__(attrs_copy)
        self.attrs["multiple"] = True

    def value_from_datadict(self, data, files, name):
        if hasattr(files, "getlist"):
            file_list = files.getlist(name)
            if not file_list or file_list == [''] or file_list == [None]:
                return None
            return file_list
        return files.get(name)


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={"accept": "image/*"}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        if not data:
            return []
        if isinstance(data, (list, tuple)):
            result = []
            for d in data:
                if d:
                    result.append(super().clean(d, initial))
            return result
        return [super().clean(data, initial)]


class ProductInlineForm(forms.ModelForm):
    thumbnail = forms.ImageField(
        widget=forms.FileInput(attrs={"accept": "image/*"}),
        required=False,
        label="Thumbnail"
    )
    product_images_upload = MultipleFileField(
        required=False,
        label="Upload Images (Select multiple)",
        help_text="Select one or multiple images at once to attach to this product."
    )
    delete_image_ids = forms.CharField(widget=forms.HiddenInput(), required=False)

    class Meta:
        model = Product
        fields = "__all__"

    def is_multipart(self):
        return True


class ProductAdmin(TabularInline):
    model = Product
    form = ProductInlineForm
    extra = 0
    fields = ("name", "description", "thumbnail", "thumbnail_preview", "price", "is_top_selling", "order", "product_images_upload", "add_picture")
    readonly_fields = ("thumbnail_preview", "add_picture")

    @admin.display(description="Thumbnail Preview")
    def thumbnail_preview(self, obj):
        if not obj or not obj.pk or not obj.thumbnail:
            return mark_safe('<span style="font-size:11px;color:#9ca3af;">No thumbnail</span>')

        try:
            url = obj.thumbnail.url
        except Exception:
            return mark_safe('<span style="font-size:11px;color:#9ca3af;">No thumbnail</span>')

        delete_script = f"""
        <script>
        if (typeof window.clearProductThumbnail !== 'function') {{
            window.clearProductThumbnail = function(event, productId) {{
                event.preventDefault();
                event.stopPropagation();

                var wrapper = document.getElementById('product-thumb-wrapper-' + productId);
                if (wrapper) {{
                    wrapper.style.display = 'none';
                }}

                var hiddenInput = document.getElementById('clear_thumbnail_' + productId);
                if (!hiddenInput) {{
                    hiddenInput = document.querySelector('input[name="clear_thumbnail_' + productId + '"]');
                }}
                if (hiddenInput) {{
                    hiddenInput.value = '1';
                }}
                return false;
            }};
        }}
        </script>
        <input type="hidden" name="clear_thumbnail_{obj.pk}" id="clear_thumbnail_{obj.pk}" value="0" />
        """

        thumb_html = (
            f'<div id="product-thumb-wrapper-{obj.pk}" style="position:relative;display:inline-block;margin:2px 0;transition:all 0.2s ease;">'
            f'<img src="{url}" style="width:40px;height:40px;object-fit:cover;border-radius:6px;border:1px solid rgba(156,163,175,0.4);" />'
            f'<button type="button" title="Remove thumbnail on save" '
            f'onclick="return clearProductThumbnail(event, {obj.pk});" '
            f'style="position:absolute;top:-5px;right:-5px;background:#ef4444;color:#ffffff;border-radius:50%;width:16px;height:16px;display:flex;align-items:center;justify-content:center;font-size:11px;font-weight:bold;line-height:1;border:none;cursor:pointer;box-shadow:0 1px 3px rgba(0,0,0,0.3);transition:transform 0.15s ease;" '
            f'onmouseover="this.style.transform=\'scale(1.25)\'" onmouseout="this.style.transform=\'scale(1)\'">'
            f'&times;'
            f'</button>'
            f'</div>'
        )

        return mark_safe(f"{delete_script}{thumb_html}")

    @admin.display(description="Attached Images")
    def add_picture(self, obj):
        if not obj or not obj.pk:
            return mark_safe(
                '<span style="font-size:11px;color:#d97706;font-weight:500;">Select images in "Upload Images" column to attach on save.</span>'
            )

        count = obj.product_images.count()
        images = list(obj.product_images.all())

        delete_script = f"""
        <script>
        if (typeof window.markProductImageForDeletion !== 'function') {{
            window.markProductImageForDeletion = function(event, imgId, productId) {{
                event.preventDefault();
                event.stopPropagation();

                var wrapper = document.getElementById('product-img-wrapper-' + imgId);
                if (wrapper) {{
                    wrapper.style.display = 'none';
                }}

                var hiddenInput = document.getElementById('delete_image_ids_' + productId);
                if (!hiddenInput) {{
                    hiddenInput = document.querySelector('input[name="delete_image_ids_' + productId + '"]');
                }}

                if (hiddenInput) {{
                    var currentVal = hiddenInput.value ? hiddenInput.value.split(',') : [];
                    if (currentVal.indexOf(String(imgId)) === -1) {{
                        currentVal.push(String(imgId));
                    }}
                    hiddenInput.value = currentVal.join(',');
                }}
                return false;
            }};
        }}
        </script>
        <input type="hidden" name="delete_image_ids_{obj.pk}" id="delete_image_ids_{obj.pk}" value="" />
        """

        thumbnails_html = ""
        for img in images:
            if img.image:
                try:
                    thumbnails_html += (
                        f'<div id="product-img-wrapper-{img.pk}" style="position:relative;display:inline-block;margin:2px 6px 2px 0;transition:all 0.2s ease;">'
                        f'<img src="{img.image.url}" style="width:34px;height:34px;object-fit:cover;border-radius:6px;border:1px solid rgba(156,163,175,0.4);" />'
                        f'<button type="button" title="Remove this image on save" '
                        f'onclick="return markProductImageForDeletion(event, {img.pk}, {obj.pk});" '
                        f'style="position:absolute;top:-5px;right:-5px;background:#ef4444;color:#ffffff;border-radius:50%;width:16px;height:16px;display:flex;align-items:center;justify-content:center;font-size:11px;font-weight:bold;line-height:1;border:none;cursor:pointer;box-shadow:0 1px 3px rgba(0,0,0,0.3);transition:transform 0.15s ease;" '
                        f'onmouseover="this.style.transform=\'scale(1.25)\'" onmouseout="this.style.transform=\'scale(1)\'">'
                        f'&times;'
                        f'</button>'
                        f'</div>'
                    )
                except Exception:
                    pass

        if thumbnails_html:
            thumbnails_html = f'<div style="display:inline-flex;align-items:center;flex-wrap:wrap;margin-right:6px;">{thumbnails_html}</div>'

        count_badge = (
            f'<span style="font-size:11px;font-weight:600;padding:2px 8px;border-radius:12px;background:rgba(99,102,241,0.12);color:#6366f1;margin-right:6px;">{count} image{"s" if count != 1 else ""}</span>'
            if count > 0
            else '<span style="font-size:11px;color:#9ca3af;">0 images</span>'
        )

        return mark_safe(
            f'{delete_script}'
            f'<div style="display:flex;align-items:center;flex-wrap:wrap;gap:4px;">'
            f'{count_badge}'
            f'{thumbnails_html}'
            f'</div>'
        )


@admin.register(ProductImage)
class ProductImageAdmin(ModelAdmin):
    list_display = ("id", "product", "image_preview", "order", "updated_at")
    list_display_links = ("id", "product")
    list_editable = ("order",)
    list_filter = ("created_at", "updated_at")
    search_fields = ("product__name",)
    ordering = ("order", "id")
    list_per_page = 25
    list_select_related = ("product",)

    @admin.display(description="Image preview")
    def image_preview(self, obj):
        return admin_image_preview(obj, "image", height=70, rounded=False)

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "bulk-upload/",
                self.admin_site.admin_view(self.bulk_upload_view),
                name="product_management_productimage_bulk_upload",
            ),
        ]
        return custom_urls + urls

    def bulk_upload_view(self, request):
        product_id = request.GET.get("product") or request.POST.get("product")
        selected_product = None
        if product_id:
            try:
                selected_product = Product.objects.get(pk=product_id)
            except Product.DoesNotExist:
                selected_product = None

        if request.method == "POST":
            product_id = request.POST.get("product")
            files = request.FILES.getlist("images")

            if not product_id:
                messages.error(request, "Please select a product.")
            elif not files:
                messages.error(request, "Please select at least one image file to upload.")
            else:
                try:
                    product = Product.objects.get(pk=product_id)
                    max_order = (
                        product.product_images.aggregate(Max("order"))["order__max"] or 0
                    )

                    created_count = 0
                    for i, f in enumerate(files, start=1):
                        ProductImage.objects.create(
                            product=product, image=f, order=max_order + i
                        )
                        created_count += 1

                    messages.success(
                        request,
                        f"Successfully uploaded {created_count} image(s) for '{product.name}'.",
                    )
                    next_url = request.POST.get("next") or reverse(
                        "admin:product_management_productimage_changelist"
                    )
                    return HttpResponseRedirect(next_url)
                except Exception as e:
                    messages.error(request, f"Error uploading images: {str(e)}")

        context = {
            **self.admin_site.each_context(request),
            "title": f"Bulk Upload Images for {selected_product.name}"
            if selected_product
            else "Bulk Upload Product Images",
            "products": Product.objects.all(),
            "selected_product": selected_product,
            "next_url": request.META.get("HTTP_REFERER", ""),
            "opts": self.model._meta,
        }
        return render(request, "admin/product_management/bulk_upload.html", context)


class ProductCategoryAdminForm(forms.ModelForm):
    class Meta:
        model = ProductCategory
        fields = "__all__"

    def is_multipart(self):
        return True


@admin.register(ProductCategory)
class ProductCategoryAdmin(ModelAdmin):
    form = ProductCategoryAdminForm
    inlines = [ProductAdmin]
    fields = ("title", "description", "product_category")
    list_display = ("title", "product_category", "total_products", "created_at")

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset.annotate(total_products_count=Count("products"))

    @admin.display(description="Total Products", ordering="total_products_count")
    def total_products(self, obj):
        return obj.total_products_count

    def save_formset(self, request, form, formset, change):
        instances = formset.save()

        # 1. Clear staged product thumbnails
        for key, value in request.POST.items():
            if key.startswith("clear_thumbnail_") and value == "1":
                try:
                    prod_id = int(key.replace("clear_thumbnail_", ""))
                    p = Product.objects.filter(pk=prod_id).first()
                    if p and p.thumbnail:
                        p.thumbnail.delete(save=False)
                        p.thumbnail = None
                        p.save(update_fields=["thumbnail"])
                except Exception:
                    pass

        # 2. Delete staged ProductImage objects across all posted delete_image_ids_<pk> fields
        for key, value in request.POST.items():
            if key.startswith("delete_image_ids_") and value:
                try:
                    prod_id = int(key.replace("delete_image_ids_", ""))
                    delete_ids = [int(x.strip()) for x in str(value).split(",") if x.strip().isdigit()]
                    if delete_ids:
                        ProductImage.objects.filter(pk__in=delete_ids, product_id=prod_id).delete()
                except Exception:
                    pass

        # 3. Upload new multi-file images
        for f in formset.forms:
            if f.instance and f.instance.pk:
                uploaded_files = request.FILES.getlist(f.add_prefix("product_images_upload"))
                if uploaded_files:
                    max_order = (
                        f.instance.product_images.aggregate(Max("order"))["order__max"] or 0
                    )
                    for i, img_file in enumerate(uploaded_files, start=1):
                        ProductImage.objects.create(
                            product=f.instance,
                            image=img_file,
                            order=max_order + i,
                        )







@admin.register(Wishlist)
class WishlistAdmin(ModelAdmin):
    list_display = ('id', 'user', 'product', 'created_at')
    list_filter = ('created_at',)
    search_fields = ('user__email', 'product__name')
    raw_id_fields = ('user', 'product')
