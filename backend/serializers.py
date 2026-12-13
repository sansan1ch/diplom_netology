"""Сериализаторы API сервиса заказа товаров."""
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from backend.models import (
    Category,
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


class ContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = Contact
        fields = (
            'id', 'city', 'street', 'house', 'structure',
            'building', 'apartment', 'phone', 'user',
        )
        read_only_fields = ('id', 'user')
        extra_kwargs = {
            'city': {'required': True},
            'street': {'required': True},
            'phone': {'required': True},
        }


class UserSerializer(serializers.ModelSerializer):
    """Профиль пользователя (чтение и частичное редактирование)."""

    contacts = ContactSerializer(read_only=True, many=True)

    class Meta:
        model = User
        fields = (
            'id', 'first_name', 'last_name', 'email',
            'company', 'position', 'type', 'contacts',
        )
        read_only_fields = ('id', 'email', 'type')


class RegisterSerializer(serializers.ModelSerializer):
    """Регистрация покупателя. Пользователь создаётся неактивным."""

    password = serializers.CharField(
        write_only=True,
        min_length=8,
        style={'input_type': 'password'},
        help_text='Пароль, не короче 8 символов',
    )

    class Meta:
        model = User
        fields = (
            'id', 'first_name', 'last_name', 'email',
            'password', 'company', 'position',
        )
        read_only_fields = ('id',)
        extra_kwargs = {
            'first_name': {'help_text': 'Имя'},
            'last_name': {'help_text': 'Фамилия'},
            'email': {'help_text': 'Логин и адрес для писем'},
            'company': {'help_text': 'Название компании'},
            'position': {'help_text': 'Должность'},
        }

    def validate_password(self, value):
        validate_password(value)
        return value

    def create(self, validated_data):
        password = validated_data.pop('password')
        return User.objects.create_user(**validated_data, password=password)


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ('id', 'name')
        read_only_fields = ('id',)


class ShopSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shop
        fields = ('id', 'name', 'url', 'state')
        read_only_fields = ('id',)


class ShopShortSerializer(serializers.ModelSerializer):
    """Краткое представление магазина для вложенного вывода."""

    class Meta:
        model = Shop
        fields = ('id', 'name')
        read_only_fields = ('id',)


class ProductSerializer(serializers.ModelSerializer):
    category = serializers.StringRelatedField()

    class Meta:
        model = Product
        fields = ('name', 'category')


class ProductParameterSerializer(serializers.ModelSerializer):
    """Настраиваемая характеристика товара в формате «имя: значение»."""

    parameter = serializers.StringRelatedField()

    class Meta:
        model = ProductParameter
        fields = ('parameter', 'value')


class ProductInfoSerializer(serializers.ModelSerializer):
    product = ProductSerializer(read_only=True)
    product_parameters = ProductParameterSerializer(read_only=True, many=True)
    shop = ShopShortSerializer(read_only=True)

    class Meta:
        model = ProductInfo
        fields = (
            'id', 'model', 'product', 'shop', 'quantity',
            'price', 'price_rrc', 'product_parameters',
        )
        read_only_fields = ('id',)


class OrderItemSerializer(serializers.ModelSerializer):
    """Запись корзины: id предложения магазина и количество."""

    class Meta:
        model = OrderItem
        fields = ('id', 'product_info', 'quantity')
        read_only_fields = ('id',)

    def validate_quantity(self, value):
        if value < 1:
            raise serializers.ValidationError('Количество должно быть больше нуля.')
        return value

    def validate_product_info(self, value):
        if not value.shop.state:
            raise serializers.ValidationError(
                f'Магазин «{value.shop.name}» не принимает заказы.'
            )
        return value


class OrderItemDetailSerializer(OrderItemSerializer):
    """Позиция заказа с деталями товара для ответа клиенту."""

    product_info = ProductInfoSerializer(read_only=True)
    sum = serializers.IntegerField(read_only=True)

    class Meta(OrderItemSerializer.Meta):
        fields = OrderItemSerializer.Meta.fields + ('sum',)


class OrderSerializer(serializers.ModelSerializer):
    ordered_items = OrderItemDetailSerializer(read_only=True, many=True)
    contact = ContactSerializer(read_only=True)
    total_sum = serializers.IntegerField(read_only=True)

    class Meta:
        model = Order
        fields = ('id', 'dt', 'state', 'total_sum', 'contact', 'ordered_items')
        read_only_fields = ('id', 'dt', 'state')


class OrderConfirmSerializer(serializers.Serializer):
    """Подтверждение заказа: корзина превращается в заказ."""

    id = serializers.IntegerField()
    contact = serializers.IntegerField()

    def validate(self, attrs):
        request = self.context['request']
        order = Order.objects.filter(
            pk=attrs['id'], user_id=request.user.id, state='basket'
        ).first()
        if order is None:
            raise serializers.ValidationError(
                {'id': 'Корзина не найдена или уже оформлена в заказ.'}
            )
        if not order.ordered_items.exists():
            raise serializers.ValidationError(
                {'id': 'Нельзя оформить пустую корзину.'}
            )

        contact = Contact.objects.filter(
            pk=attrs['contact'], user_id=request.user.id
        ).first()
        if contact is None:
            raise serializers.ValidationError(
                {'contact': 'Контакт не найден.'}
            )

        attrs['order'] = order
        attrs['contact_object'] = contact
        return attrs


class OrderStatusSerializer(serializers.Serializer):
    """Изменение статуса заказа (для сотрудников сервиса)."""

    state = serializers.ChoiceField(
        choices=[choice for choice in Order._meta.get_field('state').choices
                 if choice[0] != 'basket']
    )


class BasketUpdateSerializer(serializers.Serializer):
    """Обновление количества позиции в корзине."""

    id = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=1)


class PartnerUpdateSerializer(serializers.Serializer):
    """Загрузка прайса поставщиком: по ссылке или файлом."""

    url = serializers.URLField(required=False)
    file = serializers.FileField(required=False)

    def validate(self, attrs):
        if not attrs.get('url') and not attrs.get('file'):
            raise serializers.ValidationError(
                'Укажите url прайса или загрузите файл с прайсом.'
            )
        return attrs


class PartnerStateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shop
        fields = ('id', 'name', 'state')
        read_only_fields = ('id', 'name')


class ParameterSerializer(serializers.ModelSerializer):
    """Справочник настраиваемых характеристик товаров."""

    class Meta:
        model = Parameter
        fields = ('id', 'name')
        read_only_fields = ('id',)
