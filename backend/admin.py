"""Административная панель сервиса."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from backend.models import (
    Category,
    ConfirmEmailToken,
    Contact,
    Order,
    OrderItem,
    Parameter,
    Product,
    ProductInfo,
    ProductParameter,
    Shop,
    User,
)
from backend.services import emails


class ProductParameterInline(admin.TabularInline):
    """Характеристики товара в карточке предложения магазина."""
    model = ProductParameter
    extra = 0
    max_num = 20


class ProductInfoAdmin(admin.ModelAdmin):
    list_display = ('product', 'shop', 'model', 'price', 'price_rrc', 'quantity', 'external_id')
    list_filter = ('shop', 'product__category')
    list_select_related = ('product', 'shop')
    inlines = [ProductParameterInline]
    search_fields = ('product__name', 'model', 'shop__name')


class ProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'category')
    list_select_related = ('category',)
    search_fields = ('name',)


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('product_info', 'quantity', 'sum')
    can_delete = False

    @admin.display(description='Сумма')
    def sum(self, obj):
        return f'{obj.sum} руб.'


class OrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'dt', 'state', 'contact', 'total_sum')
    list_filter = ('state', 'dt')
    list_select_related = ('user', 'contact')
    search_fields = ('user__email',)
    inlines = [OrderItemInline]
    readonly_fields = ('total_sum',)

    @admin.display(description='Сумма')
    def total_sum(self, obj):
        return f'{obj.total_sum} руб.'

    @admin.action(description='Отправить накладную администратору')
    def send_invoice(self, request, queryset):
        for order in queryset:
            try:
                emails.send_invoice_to_admin(order)
            except Exception:
                pass
        self.message_user(request, 'Накладная отправлена.')

    @admin.action(description='Уведомить клиента')
    def notify_client(self, request, queryset):
        for order in queryset:
            try:
                emails.send_order_confirmation(order)
            except Exception:
                pass
        self.message_user(request, 'Уведомления отправлены.')

    def save_model(self, request, obj, form, change):
        if change:
            old = Order.objects.get(pk=obj.pk)
            if old.state != obj.state:
                emails.send_order_status_changed(obj, old.state, obj.state)
        super().save_model(request, obj, form, change)


class ContactAdmin(admin.ModelAdmin):
    list_display = ('user', 'city', 'street', 'phone')
    list_select_related = ('user',)
    search_fields = ('city', 'street', 'phone', 'user__email')


class CustomUserAdmin(BaseUserAdmin):
    """Кастомный администратор для кастомной модели User без username."""
    ordering = ('email',)
    list_display = ('email', 'first_name', 'last_name', 'company', 'type', 'is_active')
    list_filter = ('type', 'is_active', 'is_staff', 'is_superuser')
    search_fields = ('email', 'first_name', 'last_name')
    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('Personal info', {'fields': ('first_name', 'last_name', 'company', 'position', 'type')}),
        ('Permissions', {
            'fields': (
                'is_active', 'is_staff', 'is_superuser',
                'groups', 'user_permissions',
            )
        }),
        ('Important dates', {'fields': ('last_login', 'date_joined')}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'password1', 'password2'),
        }),
    )
    list_display_links = ('email',)


admin.site.register(User, CustomUserAdmin)
admin.site.register(Shop)
admin.site.register(Category)
admin.site.register(Product, ProductAdmin)
admin.site.register(ProductInfo, ProductInfoAdmin)
admin.site.register(Parameter)
admin.site.register(Contact, ContactAdmin)
admin.site.register(Order, OrderAdmin)
admin.site.register(OrderItem)
admin.site.register(ConfirmEmailToken)
