"""Тесты кабинета поставщика."""
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from backend.models import ProductInfo
from backend.services.import_export import import_shop_price, parse_yaml
from backend.tests.base import PRICE_YAML, create_buyer, create_contact, create_partner


class PartnerApiTests(TestCase):
    def setUp(self):
        self.partner = create_partner()
        self.client = APIClient()
        self.client.force_authenticate(self.partner)

    def test_import_price_from_file(self):
        response = self.client.post(
            '/api/v1/partner/update',
            {
                'file': SimpleUploadedFile(
                    'price.yaml',
                    PRICE_YAML.encode('utf-8'),
                    content_type='application/x-yaml',
                )
            },
            format='multipart',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['created'], 2)
        self.assertEqual(ProductInfo.objects.count(), 2)

    def test_import_price_forbidden_for_buyer(self):
        buyer = create_buyer()
        client = APIClient()
        client.force_authenticate(buyer)
        response = client.post(
            '/api/v1/partner/update',
            {'url': 'http://example.com/price.yaml'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_partner_state_toggle(self):
        response = self.client.get('/api/v1/partner/state')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['state'])

        response = self.client.post(
            '/api/v1/partner/state', {'state': False}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.partner.shop.refresh_from_db()
        self.assertFalse(self.partner.shop.state)

    def test_partner_sees_only_own_orders(self):
        import_shop_price(
            parse_yaml(PRICE_YAML),
            user=self.partner,
            shop=self.partner.shop,
        )
        product_info = ProductInfo.objects.get(external_id=100)
        buyer = create_buyer()
        contact = create_contact(buyer)

        buyer_client = APIClient()
        buyer_client.force_authenticate(buyer)
        buyer_client.post(
            '/api/v1/basket',
            {'items': [{'product_info': product_info.id, 'quantity': 2}]},
            format='json',
        )
        buyer_client.post(
            '/api/v1/order',
            {'id': buyer.orders.get(state='basket').id, 'contact': contact.id},
            format='json',
        )

        response = self.client.get('/api/v1/partner/orders')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['total_sum'], 2000)
        self.assertEqual(len(response.data[0]['ordered_items']), 1)

    def test_export_price(self):
        import_shop_price(
            parse_yaml(PRICE_YAML),
            user=self.partner,
            shop=self.partner.shop,
        )
        response = self.client.get('/api/v1/partner/export')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response['Content-Type'], 'application/x-yaml')
        self.assertIn('Тестовый магазин', response.content.decode('utf-8'))
