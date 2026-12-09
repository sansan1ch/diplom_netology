"""Маршруты API приложения backend."""
from django.http import JsonResponse
from django.urls import path
from django_rest_passwordreset.views import (
    reset_password_confirm,
    reset_password_request_token,
)

from backend.views import (
    AccountDetails,
    BasketView,
    CategoryView,
    ConfirmAccount,
    ContactView,
    LoginAccount,
    OrderDetailView,
    OrderView,
    PartnerExport,
    PartnerOrders,
    PartnerState,
    PartnerUpdate,
    ProductInfoView,
    RegisterAccount,
    ShopView,
)

app_name = 'backend'


def api_root(request):
    """Корень /api/v1/ — перечень доступных эндпоинтов."""
    return JsonResponse({
        'user': '/api/v1/user/details',
        'register': '/api/v1/user/register',
        'login': '/api/v1/user/login',
        'categories': '/api/v1/categories',
        'shops': '/api/v1/shops',
        'products': '/api/v1/products',
        'basket': '/api/v1/basket',
        'order': '/api/v1/order',
        'partner_update': '/api/v1/partner/update',
        'partner_state': '/api/v1/partner/state',
        'partner_orders': '/api/v1/partner/orders',
        'partner_export': '/api/v1/partner/export',
        'docs': '/api/docs/',
    })


urlpatterns = [
    # Корень API
    path('', api_root, name='api-root'),
    # Пользователи и авторизация
    path('user/register', RegisterAccount.as_view(), name='user-register'),
    path('user/register/confirm', ConfirmAccount.as_view(), name='user-register-confirm'),
    path('user/login', LoginAccount.as_view(), name='user-login'),
    path('user/details', AccountDetails.as_view(), name='user-details'),
    path('user/contact', ContactView.as_view(), name='user-contact'),
    path('user/password_reset', reset_password_request_token, name='password-reset'),
    path(
        'user/password_reset/confirm',
        reset_password_confirm,
        name='password-reset-confirm',
    ),
    # Каталог
    path('categories', CategoryView.as_view(), name='categories'),
    path('shops', ShopView.as_view(), name='shops'),
    path('products', ProductInfoView.as_view(), name='products'),
    # Корзина и заказы
    path('basket', BasketView.as_view(), name='basket'),
    path('order', OrderView.as_view(), name='order'),
    path('order/<int:pk>', OrderDetailView.as_view(), name='order-detail'),
    # Кабинет поставщика
    path('partner/update', PartnerUpdate.as_view(), name='partner-update'),
    path('partner/state', PartnerState.as_view(), name='partner-state'),
    path('partner/orders', PartnerOrders.as_view(), name='partner-orders'),
    path('partner/export', PartnerExport.as_view(), name='partner-export'),
]
