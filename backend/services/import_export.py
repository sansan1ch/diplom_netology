"""Импорт и экспорт прайс-листов поставщиков в формате YAML."""
import logging

import yaml
from django.db import transaction

from backend.models import (
    Category,
    Parameter,
    Product,
    ProductInfo,
    ProductParameter,
    Shop,
)

logger = logging.getLogger(__name__)


class PriceImportError(Exception):
    """Ошибка разбора или сохранения прайс-листа."""


def _as_text(value) -> str:
    """Приводит значение характеристики к строке."""
    if isinstance(value, bool):
        return 'да' if value else 'нет'
    return str(value)


@transaction.atomic
def import_shop_price(data: dict, user=None, shop: Shop | None = None) -> dict:
    """Импортирует прайс-лист магазина из разобранного YAML.

    :param data: словарь с ключами shop, categories, goods.
    :param user: пользователь-поставщик (если магазин создаётся впервые).
    :param shop: существующий магазин (при обновлении прайса).
    :return: статистика импорта.
    """
    if not isinstance(data, dict):
        raise PriceImportError('Прайс-лист должен быть YAML-объектом.')

    shop_name = data.get('shop')
    if not shop_name:
        raise PriceImportError('В прайс-листе отсутствует название магазина (shop).')

    if shop is None:
        shop, _ = Shop.objects.get_or_create(
            name=shop_name,
            defaults={'user': user},
        )
    else:
        # Название магазина могло измениться в новом прайсе.
        if shop.name != shop_name:
            shop.name = shop_name
            shop.save(update_fields=['name'])

    if user is not None and shop.user_id is None:
        shop.user = user
        shop.save(update_fields=['user'])

    categories = data.get('categories') or []
    if not isinstance(categories, list):
        raise PriceImportError('Поле categories должно быть списком.')

    for category_data in categories:
        if 'id' not in category_data or 'name' not in category_data:
            raise PriceImportError('У категории должны быть поля id и name.')
        category, _ = Category.objects.update_or_create(
            id=category_data['id'],
            defaults={'name': category_data['name']},
        )
        category.shops.add(shop)

    goods = data.get('goods') or []
    if not isinstance(goods, list):
        raise PriceImportError('Поле goods должно быть списком.')

    created_count = 0
    updated_count = 0
    external_ids = []

    for item in goods:
        required_fields = {'id', 'category', 'name', 'price', 'quantity'}
        missing = required_fields - set(item)
        if missing:
            raise PriceImportError(
                f"У товара отсутствуют поля: {', '.join(sorted(missing))}."
            )

        try:
            category = Category.objects.get(pk=item['category'])
        except Category.DoesNotExist as exc:
            raise PriceImportError(
                f"Категория {item['category']} не найдена в прайсе."
            ) from exc

        product, _ = Product.objects.get_or_create(
            name=item['name'],
            category=category,
        )
        product_info, created = ProductInfo.objects.update_or_create(
            product=product,
            shop=shop,
            external_id=item['id'],
            defaults={
                'model': item.get('model', ''),
                'price': item['price'],
                'price_rrc': item.get('price_rrc', item['price']),
                'quantity': item['quantity'],
            },
        )
        external_ids.append(item['id'])
        if created:
            created_count += 1
        else:
            updated_count += 1

        # Характеристики товара могут быть любыми — набор определяется прайсом.
        parameters = item.get('parameters') or {}
        if not isinstance(parameters, dict):
            raise PriceImportError(
                f"Поле parameters товара {item['id']} должно быть словарём."
            )

        actual_parameter_ids = []
        for name, value in parameters.items():
            parameter, _ = Parameter.objects.get_or_create(name=name)
            ProductParameter.objects.update_or_create(
                product_info=product_info,
                parameter=parameter,
                defaults={'value': _as_text(value)},
            )
            actual_parameter_ids.append(parameter.id)

        # Удаляем характеристики, которых больше нет в прайсе.
        product_info.product_parameters.exclude(
            parameter_id__in=actual_parameter_ids
        ).delete()

    # Удаляем предложения, которые поставщик убрал из прайса.
    outdated = shop.product_infos.exclude(external_id__in=external_ids)
    deleted_count = outdated.count()
    outdated.delete()

    logger.info(
        'Импорт прайса «%s»: создано %s, обновлено %s, удалено %s.',
        shop.name, created_count, updated_count, deleted_count,
    )
    return {
        'shop': shop.name,
        'created': created_count,
        'updated': updated_count,
        'deleted': deleted_count,
    }


def parse_yaml(content: bytes | str) -> dict:
    """Разбирает YAML-документ с защитой от небезопасных конструкций."""
    try:
        return yaml.safe_load(content)
    except yaml.YAMLError as exc:
        raise PriceImportError(f'Некорректный YAML: {exc}') from exc


def export_shop_price(shop: Shop) -> str:
    """Формирует YAML-прайс магазина для скачивания."""
    categories = list(
        shop.categories.order_by('id').values('id', 'name')
    )
    goods = []
    product_infos = (
        shop.product_infos
        .select_related('product__category')
        .prefetch_related('product_parameters__parameter')
        .order_by('external_id')
    )
    for product_info in product_infos:
        goods.append({
            'id': product_info.external_id,
            'category': product_info.product.category_id,
            'model': product_info.model,
            'name': product_info.product.name,
            'price': product_info.price,
            'price_rrc': product_info.price_rrc,
            'quantity': product_info.quantity,
            'parameters': {
                item.parameter.name: item.value
                for item in product_info.product_parameters.all()
            },
        })

    return yaml.safe_dump(
        {'shop': shop.name, 'categories': categories, 'goods': goods},
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
    )
