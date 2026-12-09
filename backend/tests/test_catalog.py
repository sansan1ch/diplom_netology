"""Тесты каталога и импорта прайс-листов."""
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from backend.models import Category, ProductInfo
from backend.services.import_export import (
    PriceImportError,
    export_shop_price,
    import_shop_price,
    parse_yaml,
)
from backend.tests.base import PRICE_YAML, create_partner


class CatalogApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.partner = create_partner()
        data = parse_yaml(PRICE_YAML)
        self.stats = import_shop_price(
            data, user=self.partner, shop=self.partner.shop
        )

    def test_import_creates_products_and_parameters(self):
        self.assertEqual(self.stats['created'], 2)
        product_info = ProductInfo.objects.get(external_id=100)
        self.assertEqual(product_info.price, 1000)
        self.assertEqual(product_info.product_parameters.count(), 2)
        self.assertEqual(Category.objects.count(), 1)

    def test_import_is_idempotent_and_updates_price(self):
        data = parse_yaml(PRICE_YAML)
        data['goods'][0]['price'] = 2000
        stats = import_shop_price(
            data, user=self.partner, shop=self.partner.shop
        )

        self.assertEqual(stats['created'], 0)
        self.assertEqual(stats['updated'], 2)
        self.assertEqual(
            ProductInfo.objects.get(external_id=100).price, 2000
        )

    def test_import_removes_products_missing_from_new_price(self):
        data = parse_yaml(PRICE_YAML)
        data['goods'] = data['goods'][:1]
        stats = import_shop_price(
            data, user=self.partner, shop=self.partner.shop
        )
        self.assertEqual(stats['deleted'], 1)
        self.assertEqual(ProductInfo.objects.count(), 1)

    def test_import_rejects_invalid_yaml(self):
        with self.assertRaises(PriceImportError):
            import_shop_price(
                {'shop': 'X', 'goods': 'not-a-list'},
                user=self.partner,
                shop=self.partner.shop,
            )

    def test_products_list_with_filters(self):
        response = self.client.get('/api/v1/products')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 2)

        response = self.client.get('/api/v1/products', {'search': 'смартфон'})
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['price'], 1000)

        response = self.client.get(
            '/api/v1/products',
            {'min_price': 500, 'max_price': 1500, 'ordering': '-price'},
        )
        prices = [item['price'] for item in response.data['results']]
        self.assertEqual(prices, [1000])

    def test_products_hidden_when_shop_disabled(self):
        self.partner.shop.state = False
        self.partner.shop.save(update_fields=['state'])

        response = self.client.get('/api/v1/products')
        self.assertEqual(response.data['count'], 0)

    def test_export_returns_yaml(self):
        content = export_shop_price(self.partner.shop)
        data = parse_yaml(content)
        self.assertEqual(data['shop'], 'Тестовый магазин')
        self.assertEqual(len(data['goods']), 2)
