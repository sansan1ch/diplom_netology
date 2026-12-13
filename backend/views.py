"""API-представления сервиса заказа товаров."""
import json
import logging

import requests
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Prefetch, Q
from django.http import HttpResponse
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.generics import CreateAPIView, ListAPIView, RetrieveAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from backend.models import (
    Category,
    ConfirmEmailToken,
    Contact,
    Order,
    OrderItem,
    ProductInfo,
    Shop,
    User,
)
from backend.serializers import (
    BasketUpdateSerializer,
    CategorySerializer,
    ContactSerializer,
    OrderConfirmSerializer,
    OrderItemSerializer,
    OrderSerializer,
    OrderStatusSerializer,
    PartnerStateSerializer,
    PartnerUpdateSerializer,
    ProductInfoSerializer,
    RegisterSerializer,
    ShopSerializer,
    UserSerializer,
)
from backend.services import emails
from backend.services.import_export import (
    PriceImportError,
    export_shop_price,
    import_shop_price,
    parse_yaml,
)

logger = logging.getLogger(__name__)


def _error(message, http_status=status.HTTP_400_BAD_REQUEST, field=None):
    """Единый формат ошибки API."""
    errors = {field: message} if field else message
    return Response(
        {'Status': False, 'Errors': errors},
        status=http_status,
    )


def _shop_for_user(user):
    """Возвращает магазин пользователя или None."""
    return Shop.objects.filter(user=user).first()


def _basket_queryset(user):
    """Корзина пользователя с подгруженными связями."""
    return (
        Order.objects
        .filter(user=user, state='basket')
        .prefetch_related(
            'ordered_items__product_info__product__category',
            'ordered_items__product_info__product_parameters__parameter',
            'ordered_items__product_info__shop',
        )
    )


def _orders_queryset(user):
    """Оформленные заказы пользователя."""
    return (
        Order.objects
        .filter(user=user)
        .exclude(state='basket')
        .select_related('contact', 'user')
        .prefetch_related(
            'ordered_items__product_info__product__category',
            'ordered_items__product_info__product_parameters__parameter',
            'ordered_items__product_info__shop',
        )
    )


class RegisterAccount(CreateAPIView):
    """Регистрация покупателя с подтверждением email."""

    permission_classes = [AllowAny]
    serializer_class = RegisterSerializer
    queryset = User.objects.none()

    @extend_schema(
        responses={201: OpenApiTypes.OBJECT},
        description='Создаёт неактивного пользователя и отправляет токен на email.',
    )
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {'Status': True, 'user_id': user.id},
            status=status.HTTP_201_CREATED,
        )


class ConfirmAccount(APIView):
    """Подтверждение email по токену из письма."""

    permission_classes = [AllowAny]

    @extend_schema(
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT},
        description='Активирует пользователя по паре email + token.',
    )
    def post(self, request):
        email = request.data.get('email')
        token_key = request.data.get('token')
        if not email or not token_key:
            return _error('Не указаны все необходимые аргументы: email, token')

        token = ConfirmEmailToken.objects.filter(
            user__email=email, key=token_key
        ).select_related('user').first()
        if token is None:
            return _error('Неправильно указан токен или email')

        user = token.user
        user.is_active = True
        user.save(update_fields=['is_active'])
        ConfirmEmailToken.objects.filter(user=user).delete()
        return Response({'Status': True})


class AccountDetails(APIView):
    """Профиль текущего пользователя."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=UserSerializer)
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    @extend_schema(
        request=UserSerializer,
        responses={200: OpenApiTypes.OBJECT},
        description='Обновляет профиль и/или пароль пользователя.',
    )
    def post(self, request):
        if 'password' in request.data:
            try:
                validate_password(request.data['password'], user=request.user)
            except ValidationError as error:
                return _error(list(error.messages), field='password')
            request.user.set_password(request.data['password'])

        serializer = UserSerializer(
            request.user, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({'Status': True})


class LoginAccount(APIView):
    """Авторизация по email и паролю, возвращает токен."""

    permission_classes = [AllowAny]

    @extend_schema(
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT},
        description='Возвращает Token для заголовка Authorization: Token <key>.',
    )
    def post(self, request):
        email = request.data.get('email')
        password = request.data.get('password')
        if not email or not password:
            return _error('Не указаны все необходимые аргументы: email, password')

        user = User.objects.filter(email=email).first()
        if user is not None and not user.is_active:
            return _error(
                'Аккаунт не подтверждён. Проверьте почту и подтвердите регистрацию.',
                http_status=status.HTTP_403_FORBIDDEN,
            )

        user = authenticate(request, username=email, password=password)
        if user is None:
            return _error(
                'Не удалось авторизовать',
                http_status=status.HTTP_401_UNAUTHORIZED,
            )
        if not user.is_active:
            return _error(
                'Аккаунт не подтверждён. Проверьте почту и подтвердите регистрацию.',
                http_status=status.HTTP_403_FORBIDDEN,
            )

        token, _ = Token.objects.get_or_create(user=user)
        return Response({'Status': True, 'Token': token.key})


class CategoryView(ListAPIView):
    """Список категорий товаров."""

    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [AllowAny]


class ShopView(ListAPIView):
    """Список магазинов, принимающих заказы."""

    queryset = Shop.objects.filter(state=True)
    serializer_class = ShopSerializer
    permission_classes = [AllowAny]


class ProductInfoView(APIView):
    """Каталог товаров с фильтрацией, поиском и сортировкой."""

    permission_classes = [AllowAny]

    @extend_schema(
        parameters=[
            OpenApiParameter('shop_id', OpenApiTypes.INT, description='ID магазина'),
            OpenApiParameter('category_id', OpenApiTypes.INT, description='ID категории'),
            OpenApiParameter('search', OpenApiTypes.STR, description='Поиск по названию/модели'),
            OpenApiParameter('min_price', OpenApiTypes.INT, description='Цена от'),
            OpenApiParameter('max_price', OpenApiTypes.INT, description='Цена до'),
            OpenApiParameter(
                'ordering', OpenApiTypes.STR,
                description='Сортировка: price, -price, quantity, -quantity',
            ),
        ],
        responses=ProductInfoSerializer(many=True),
    )
    def get(self, request):
        query = Q(shop__state=True)

        shop_id = request.query_params.get('shop_id')
        category_id = request.query_params.get('category_id')
        search = request.query_params.get('search')
        min_price = request.query_params.get('min_price')
        max_price = request.query_params.get('max_price')

        if shop_id:
            query &= Q(shop_id=shop_id)
        if category_id:
            query &= Q(product__category_id=category_id)
        if search:
            query &= (
                Q(product__name__icontains=search)
                | Q(model__icontains=search)
                | Q(product__category__name__icontains=search)
            )
        if min_price:
            query &= Q(price__gte=min_price)
        if max_price:
            query &= Q(price__lte=max_price)

        queryset = (
            ProductInfo.objects
            .filter(query)
            .select_related('shop', 'product__category')
            .prefetch_related('product_parameters__parameter')
            .distinct()
        )

        ordering = request.query_params.get('ordering', 'price')
        if ordering in ('price', '-price', 'quantity', '-quantity'):
            queryset = queryset.order_by(ordering)
        else:
            queryset = queryset.order_by('price')

        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(queryset, request)
        serializer = ProductInfoSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)


class BasketView(APIView):
    """Работа с корзиной: просмотр, добавление, изменение, удаление."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OrderSerializer(many=True))
    def get(self, request):
        serializer = OrderSerializer(
            _basket_queryset(request.user), many=True
        )
        return Response(serializer.data)

    @extend_schema(
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT},
        description=(
            'Добавляет позиции в корзину. items — JSON-массив объектов '
            '{"product_info": id, "quantity": n} (можно строкой JSON).'
        ),
    )
    def post(self, request):
        items = request.data.get('items')
        if not items:
            return _error('Не указаны все необходимые аргументы: items')

        if isinstance(items, str):
            try:
                items = json.loads(items)
            except ValueError:
                return _error('Неверный формат запроса: items должен быть JSON')
        if not isinstance(items, list):
            return _error('items должен быть массивом объектов')

        created = 0
        with transaction.atomic():
            basket, _ = Order.objects.get_or_create(
                user=request.user, state='basket'
            )
            prepared_items = []
            for item_data in items:
                serializer = OrderItemSerializer(data=item_data)
                serializer.is_valid(raise_exception=True)
                product_info = serializer.validated_data['product_info']
                quantity = serializer.validated_data['quantity']

                order_item = OrderItem.objects.filter(
                    order=basket, product_info=product_info
                ).first()
                total_quantity = quantity + (
                    order_item.quantity if order_item else 0
                )
                if total_quantity > product_info.quantity:
                    message = (
                        f'Товара «{product_info.product.name}» доступно только '
                        f'{product_info.quantity} шт.'
                    )
                    transaction.set_rollback(True)
                    return _error(message, field='quantity')
                prepared_items.append(
                    (order_item, product_info, quantity, total_quantity)
                )

            for order_item, product_info, quantity, total_quantity in prepared_items:
                if order_item:
                    order_item.quantity = total_quantity
                    order_item.save(update_fields=['quantity'])
                else:
                    OrderItem.objects.create(
                        order=basket,
                        product_info=product_info,
                        quantity=quantity,
                    )
                created += 1

        return Response({'Status': True, 'Создано объектов': created})

    @extend_schema(
        request=BasketUpdateSerializer(many=True),
        responses={200: OpenApiTypes.OBJECT},
        description='Обновляет количество позиций: [{"id": 1, "quantity": 3}].',
    )
    def put(self, request):
        items = request.data.get('items')
        if not items:
            return _error('Не указаны все необходимые аргументы: items')
        if isinstance(items, str):
            try:
                items = json.loads(items)
            except ValueError:
                return _error('Неверный формат запроса: items должен быть JSON')
        if not isinstance(items, list):
            return _error('items должен быть массивом объектов')

        basket = Order.objects.filter(
            user=request.user, state='basket'
        ).first()
        if basket is None:
            return _error('Корзина пуста')

        updated = 0
        for item_data in items:
            serializer = BasketUpdateSerializer(data=item_data)
            serializer.is_valid(raise_exception=True)
            order_item = OrderItem.objects.filter(
                pk=serializer.validated_data['id'],
                order=basket,
            ).select_related('product_info').first()
            if order_item is None:
                continue
            quantity = serializer.validated_data['quantity']
            if quantity > order_item.product_info.quantity:
                return _error(
                    f'Товара «{order_item.product_info.product.name}» доступно '
                    f'только {order_item.product_info.quantity} шт.',
                    field='quantity',
                )
            order_item.quantity = quantity
            order_item.save(update_fields=['quantity'])
            updated += 1

        return Response({'Status': True, 'Обновлено объектов': updated})

    @extend_schema(
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT},
        description='Удаляет позиции корзины: items = "1,2,3".',
    )
    def delete(self, request):
        items = request.data.get('items')
        if not items:
            return _error('Не указаны все необходимые аргументы: items')

        if isinstance(items, str):
            items_list = [item.strip() for item in items.split(',')]
        elif isinstance(items, list):
            items_list = items
        else:
            return _error('items должен быть строкой "1,2" или массивом id')

        ids = [int(item) for item in items_list if str(item).isdigit()]
        if not ids:
            return _error('Не указаны корректные id позиций')

        deleted_count, _ = OrderItem.objects.filter(
            order__user=request.user,
            order__state='basket',
            id__in=ids,
        ).delete()
        return Response({'Status': True, 'Удалено объектов': deleted_count})


class ContactView(APIView):
    """Управление адресами доставки пользователя."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ContactSerializer(many=True))
    def get(self, request):
        contacts = Contact.objects.filter(user=request.user)
        return Response(ContactSerializer(contacts, many=True).data)

    @extend_schema(request=ContactSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = ContactSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(user=request.user)
        return Response({'Status': True, 'id': serializer.instance.id})

    @extend_schema(
        request=ContactSerializer,
        responses={200: OpenApiTypes.OBJECT},
        description='Обновляет контакт по id.',
    )
    def put(self, request):
        contact_id = request.data.get('id')
        if not contact_id or not str(contact_id).isdigit():
            return _error('Не указаны все необходимые аргументы: id')

        contact = Contact.objects.filter(
            pk=contact_id, user=request.user
        ).first()
        if contact is None:
            return _error('Контакт не найден', status.HTTP_404_NOT_FOUND)

        serializer = ContactSerializer(contact, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({'Status': True})

    @extend_schema(
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT},
        description='Удаляет контакты: items = "1,2".',
    )
    def delete(self, request):
        items = request.data.get('items')
        if not items:
            return _error('Не указаны все необходимые аргументы: items')

        if isinstance(items, str):
            items_list = [item.strip() for item in items.split(',')]
        elif isinstance(items, list):
            items_list = items
        else:
            return _error('items должен быть строкой "1,2" или массивом id')

        ids = [int(item) for item in items_list if str(item).isdigit()]
        if not ids:
            return _error('Не указаны корректные id контактов')

        deleted_count, _ = Contact.objects.filter(
            user=request.user, id__in=ids
        ).delete()
        return Response({'Status': True, 'Удалено объектов': deleted_count})


class OrderView(APIView):
    """Оформление и просмотр заказов покупателя."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OrderSerializer(many=True))
    def get(self, request):
        serializer = OrderSerializer(
            _orders_queryset(request.user), many=True
        )
        return Response(serializer.data)

    @extend_schema(
        request=OrderConfirmSerializer,
        responses={200: OpenApiTypes.OBJECT},
        description=(
            'Подтверждает заказ из корзины: {id: <id корзины>, contact: <id контакта>}. '
            'Клиенту отправляется подтверждение, администратору — накладная.'
        ),
    )
    def post(self, request):
        serializer = OrderConfirmSerializer(
            data=request.data, context={'request': request}
        )
        serializer.is_valid(raise_exception=True)

        order = serializer.validated_data['order']
        contact = serializer.validated_data['contact_object']

        order.contact = contact
        order.state = 'new'
        order.save(update_fields=['contact', 'state'])

        # Письма не должны ломать оформление заказа.
        try:
            emails.send_order_confirmation(order)
            emails.send_invoice_to_admin(order)
        except Exception:  # noqa: BLE001
            logger.exception('Ошибка отправки писем по заказу №%s', order.pk)

        return Response({'Status': True, 'order_id': order.pk})


class OrderDetailView(RetrieveAPIView):
    """Детали заказа. Сотрудник может изменить статус через PATCH."""

    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = (
            Order.objects
            .exclude(state='basket')
            .select_related('contact', 'user')
            .prefetch_related(
                'ordered_items__product_info__product__category',
                'ordered_items__product_info__product_parameters__parameter',
                'ordered_items__product_info__shop',
            )
        )
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(user=self.request.user)

    @extend_schema(
        request=OrderStatusSerializer,
        responses={200: OrderSerializer},
        description='Меняет статус заказа (только для сотрудников).',
    )
    def patch(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return _error(
                'Изменять статус заказа может только сотрудник сервиса',
                status.HTTP_403_FORBIDDEN,
            )
        order = self.get_object()
        serializer = OrderStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        old_state = order.state
        order.state = serializer.validated_data['state']
        order.save(update_fields=['state'])
        if old_state != order.state:
            emails.send_order_status_changed(order, old_state, order.state)
        return Response(OrderSerializer(order).data)


class PartnerUpdate(APIView):
    """Загрузка прайс-листа поставщиком (по URL или файлом)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=PartnerUpdateSerializer,
        responses={200: OpenApiTypes.OBJECT},
        description='Импортирует YAML-прайс магазина текущего пользователя.',
    )
    def post(self, request):
        if request.user.type != 'shop':
            return _error(
                'Доступно только для магазинов',
                status.HTTP_403_FORBIDDEN,
            )

        serializer = PartnerUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if serializer.validated_data.get('url'):
            try:
                response = requests.get(
                    serializer.validated_data['url'], timeout=15
                )
                response.raise_for_status()
            except requests.RequestException as error:
                return _error(f'Не удалось загрузить прайс: {error}')
            content = response.content
        else:
            content = serializer.validated_data['file'].read()

        try:
            data = parse_yaml(content)
            shop = _shop_for_user(request.user)
            stats = import_shop_price(
                data, user=request.user, shop=shop
            )
        except PriceImportError as error:
            return _error(str(error))

        return Response({'Status': True, **stats})


class PartnerState(APIView):
    """Просмотр и переключение приёма заказов магазином."""

    permission_classes = [IsAuthenticated]

    def _get_shop(self, request):
        if request.user.type != 'shop':
            return None, _error(
                'Доступно только для магазинов',
                status.HTTP_403_FORBIDDEN,
            )
        shop = _shop_for_user(request.user)
        if shop is None:
            return None, _error(
                'У пользователя нет магазина. Сначала загрузите прайс.',
                status.HTTP_404_NOT_FOUND,
            )
        return shop, None

    @extend_schema(responses=PartnerStateSerializer)
    def get(self, request):
        shop, error = self._get_shop(request)
        if error:
            return error
        return Response(PartnerStateSerializer(shop).data)

    @extend_schema(
        request=PartnerStateSerializer,
        responses={200: OpenApiTypes.OBJECT},
        description='Принимает {"state": true/false}.',
    )
    def post(self, request):
        shop, error = self._get_shop(request)
        if error:
            return error
        serializer = PartnerStateSerializer(
            shop, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({'Status': True})


class PartnerOrders(APIView):
    """Заказы, в которых есть товары магазина текущего поставщика."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=OrderSerializer(many=True))
    def get(self, request):
        if request.user.type != 'shop':
            return _error(
                'Доступно только для магазинов',
                status.HTTP_403_FORBIDDEN,
            )

        partner_items = (
            OrderItem.objects
            .filter(product_info__shop__user=request.user)
            .select_related(
                'product_info__product__category',
                'product_info__shop',
            )
            .prefetch_related('product_info__product_parameters__parameter')
        )
        orders = (
            Order.objects
            .filter(ordered_items__product_info__shop__user=request.user)
            .exclude(state='basket')
            .select_related('contact', 'user')
            .prefetch_related(Prefetch('ordered_items', queryset=partner_items))
            .distinct()
        )
        return Response(OrderSerializer(orders, many=True).data)


class PartnerExport(APIView):
    """Экспорт прайс-листа магазина в YAML."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        responses={(200, 'application/x-yaml'): OpenApiTypes.BINARY},
        description='Скачивает текущий прайс магазина в YAML.',
    )
    def get(self, request):
        if request.user.type != 'shop':
            return _error(
                'Доступно только для магазинов',
                status.HTTP_403_FORBIDDEN,
            )
        shop = _shop_for_user(request.user)
        if shop is None:
            return _error('Магазин не найден', status.HTTP_404_NOT_FOUND)

        content = export_shop_price(shop)
        response = HttpResponse(content, content_type='application/x-yaml')
        response['Content-Disposition'] = (
            f'attachment; filename="price_{shop.id}.yaml"'
        )
        return response
