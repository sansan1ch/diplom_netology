"""Общие помощники для тестов."""
from backend.models import Contact, Shop, User

TEST_PASSWORD = 'BanaNa-2026-x'

PRICE_YAML = """
shop: Тестовый магазин
categories:
  - id: 1
    name: Смартфоны
goods:
  - id: 100
    category: 1
    model: test/model-one
    name: Тестовый смартфон
    price: 1000
    price_rrc: 1200
    quantity: 5
    parameters:
      "Цвет": черный
      "Память (Гб)": 128
  - id: 101
    category: 1
    model: test/model-two
    name: Тестовый чехол
    price: 300
    price_rrc: 350
    quantity: 2
    parameters:
      "Материал": силикон
"""


def create_buyer(email: str = 'buyer@example.com') -> User:
    """Активный покупатель."""
    return User.objects.create_user(
        email=email,
        password=TEST_PASSWORD,
        first_name='Иван',
        last_name='Иванов',
        is_active=True,
    )


def create_partner(email: str = 'shop@example.com') -> User:
    """Пользователь-поставщик с магазином."""
    user = User.objects.create_user(
        email=email,
        password=TEST_PASSWORD,
        first_name='Пётр',
        last_name='Поставщиков',
        type='shop',
        is_active=True,
    )
    Shop.objects.create(name='Тестовый магазин', user=user)
    return user


def create_contact(user: User) -> Contact:
    """Контакт пользователя по умолчанию."""
    return Contact.objects.create(
        user=user,
        city='Москва',
        street='Тверская',
        house='1',
        phone='+79990000000',
    )
