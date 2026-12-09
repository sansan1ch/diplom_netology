# Сервис заказа товаров для розничных сетей

Backend-часть сервиса заказа товаров на Django REST Framework. Реализована базовая
часть дипломного проекта Netology: каталог товаров с настраиваемыми характеристиками,
корзина, оформление заказов, кабинет поставщика, импорт/экспорт прайсов в YAML и
email-уведомления.

## Возможности

- **Пользователи**
  - регистрация покупателя с подтверждением email по токену;
  - авторизация по email/паролю с выдачей DRF-токена;
  - восстановление пароля через `django-rest-passwordreset`;
  - профиль пользователя и управление адресами доставки (CRUD).
- **Каталог**
  - категории, магазины, товары;
  - фильтрация по магазину и категории, поиск, фильтр по цене, сортировка;
  - пагинация;
  - **настраиваемые характеристики** товара (`Parameter` + `ProductParameter`):
    набор характеристик определяется прайс-листом поставщика, а не фиксированной схемой.
- **Корзина и заказы**
  - добавление/изменение/удаление позиций;
  - контроль остатков: нельзя заказать больше, чем есть у поставщика;
  - оформление заказа с привязкой адреса доставки;
  - список и детали заказов;
  - смена статуса заказа сотрудником с уведомлением клиента.
- **Кабинет поставщика**
  - импорт прайса по URL или загруженным файлом (YAML);
  - включение/отключение приёма заказов;
  - список заказов, содержащих товары поставщика;
  - экспорт текущего прайса в YAML.
- **Уведомления**
  - подтверждение регистрации;
  - сброс пароля;
  - подтверждение приёма заказа клиенту;
  - накладная администратору с группировкой позиций по поставщикам;
  - уведомление об изменении статуса заказа.
- **Документация**
  - Swagger UI: `/api/docs/`, OpenAPI-схема: `/api/schema/`.

## Технологии

Django, Django REST Framework, `django-rest-passwordreset`, `drf-spectacular`,
PyYAML, requests, python-dotenv. База данных — SQLite (по умолчанию) или PostgreSQL.

## Запуск

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux/macOS
source .venv/bin/activate

pip install -r requirements.txt
```

Скопируйте `.env.example` в `.env` и при необходимости задайте SMTP-параметры,
`ADMIN_EMAIL` и настройки БД. По умолчанию письма печатаются в консоль.

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py import_products data/shop1.yaml
python manage.py runserver
```

- API: `http://127.0.0.1:8000/api/v1/` (корень отдаёт JSON-список эндпоинтов)
- Swagger: `http://127.0.0.1:8000/api/docs/`
- Админка: `http://127.0.0.1:8000/admin/`

## Тесты

```bash
python manage.py test backend
```

29 тестов покрывают регистрацию/авторизацию, импорт и экспорт прайсов, каталог,
корзину, оформление заказов, смену статуса, письма и кабинет поставщика.

## Основные эндпоинты

| Метод | URL | Описание |
|-------|-----|----------|
| POST | `/api/v1/user/register` | Регистрация покупателя |
| POST | `/api/v1/user/register/confirm` | Подтверждение email (`email`, `token`) |
| POST | `/api/v1/user/login` | Авторизация, возвращает `Token` |
| GET/POST | `/api/v1/user/details` | Профиль / обновление профиля |
| GET/POST/PUT/DELETE | `/api/v1/user/contact` | Адреса доставки |
| POST | `/api/v1/user/password_reset` | Запрос сброса пароля |
| POST | `/api/v1/user/password_reset/confirm` | Установка нового пароля |
| GET | `/api/v1/categories` | Категории |
| GET | `/api/v1/shops` | Магазины, принимающие заказы |
| GET | `/api/v1/products` | Каталог (`shop_id`, `category_id`, `search`, `min_price`, `max_price`, `ordering`) |
| GET/POST/PUT/DELETE | `/api/v1/basket` | Корзина |
| GET/POST | `/api/v1/order` | Список заказов / оформление заказа |
| GET/PATCH | `/api/v1/order/<id>` | Детали заказа / смена статуса (сотрудник) |
| POST | `/api/v1/partner/update` | Импорт прайса (`url` или `file`) |
| GET/POST | `/api/v1/partner/state` | Статус приёма заказов |
| GET | `/api/v1/partner/orders` | Заказы поставщика |
| GET | `/api/v1/partner/export` | Экспорт прайса в YAML |

Аутентификация: заголовок `Authorization: Token <ключ из /user/login>`.

## Формат прайс-листа

```yaml
shop: Связной
categories:
  - id: 224
    name: Смартфоны
goods:
  - id: 4216292
    category: 224
    model: apple/iphone/xs-max
    name: Смартфон Apple iPhone XS Max 512GB
    price: 110000
    price_rrc: 116990
    quantity: 14
    parameters:            # любые характеристики — они и есть «настраиваемые поля»
      "Диагональ (дюйм)": 6.5
      "Встроенная память (Гб)": 512
      "Цвет": золотистый
```

Повторный импорт обновляет цены и остатки, добавляет новые товары и удаляет те,
которых больше нет в прайсе. Характеристики, отсутствующие в новом прайсе, удаляются.

## Структура проекта

```
config/                     настройки, корневые маршруты, WSGI/ASGI
backend/
  models.py                 модели предметной области
  serializers.py            сериализаторы API
  views.py                  API-представления
  urls.py                   маршруты API
  admin.py                  админка (заказы, товары, характеристики)
  signals.py                письма при регистрации и сбросе пароля
  services/
    import_export.py        импорт/экспорт YAML-прайсов
    emails.py               шаблонные email-уведомления
  management/commands/      import_products
  tests/                    тесты API и сервисов
data/shop1.yaml             пример прайса для импорта
templates/email/            текстовые шаблоны писем
```

## Реализованные пункты продвинутой части

- экспорт товаров в YAML;
- админка заказов с проставлением статуса и уведомлением клиента;
- документация OpenAPI/Swagger.
