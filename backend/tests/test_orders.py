"""Тесты корзины, контактов и оформления заказов."""
from django.core import mail
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from backend.models import Order, OrderItem, ProductInfo, User
from backend.services.import_export import import_shop_price, parse_yaml
from backend.tests.base import PRICE_YAML, create_buyer, create_contact, create_partner


class BasketApiTests(TestCase):
    def setUp(self):
        self.buyer = create_buyer()
        self.partner = create_partner()
        import_shop_price(
            parse_yaml(PRICE_YAML),
            user=self.partner,
            shop=self.partner.shop,
        )
        self.product_info = ProductInfo.objects.get(external_id=100)
        self.client = APIClient()
        self.client.force_authenticate(self.buyer)

    def test_basket_requires_authentication(self):
        response = APIClient().get('/api/v1/basket')
        self.assertIn(
            response.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

    def test_add_items_and_get_total_sum(self):
        response = self.client.post(
            '/api/v1/basket',
            {'items': [{'product_info': self.product_info.id, 'quantity': 2}]},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['Создано объектов'], 1)

        response = self.client.get('/api/v1/basket')
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['total_sum'], 2000)
        self.assertEqual(
            response.data[0]['ordered_items'][0]['quantity'], 2
        )

    def test_add_existing_item_increases_quantity(self):
        payload = {
            'items': [{'product_info': self.product_info.id, 'quantity': 2}]
        }
        self.client.post('/api/v1/basket', payload, format='json')
        self.client.post(
            '/api/v1/basket',
            {'items': [{'product_info': self.product_info.id, 'quantity': 1}]},
            format='json',
        )

        item = OrderItem.objects.get(product_info=self.product_info)
        self.assertEqual(item.quantity, 3)

    def test_cannot_add_more_than_available(self):
        response = self.client.post(
            '/api/v1/basket',
            {'items': [{'product_info': self.product_info.id, 'quantity': 50}]},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(OrderItem.objects.exists())

    def test_update_and_delete_items(self):
        self.client.post(
            '/api/v1/basket',
            {'items': [{'product_info': self.product_info.id, 'quantity': 1}]},
            format='json',
        )
        item = OrderItem.objects.get()

        response = self.client.put(
            '/api/v1/basket',
            {'items': [{'id': item.id, 'quantity': 4}]},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        item.refresh_from_db()
        self.assertEqual(item.quantity, 4)

        response = self.client.delete(
            '/api/v1/basket',
            {'items': str(item.id)},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(OrderItem.objects.exists())


class OrderApiTests(TestCase):
    def setUp(self):
        self.buyer = create_buyer()
        self.partner = create_partner()
        import_shop_price(
            parse_yaml(PRICE_YAML),
            user=self.partner,
            shop=self.partner.shop,
        )
        self.product_info = ProductInfo.objects.get(external_id=100)
        self.contact = create_contact(self.buyer)

        self.client = APIClient()
        self.client.force_authenticate(self.buyer)
        self.client.post(
            '/api/v1/basket',
            {'items': [{'product_info': self.product_info.id, 'quantity': 2}]},
            format='json',
        )
        self.basket = Order.objects.get(user=self.buyer, state='basket')

    def test_confirm_order_and_send_emails(self):
        mail.outbox.clear()

        response = self.client.post(
            '/api/v1/order',
            {'id': self.basket.id, 'contact': self.contact.id},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.basket.refresh_from_db()
        self.assertEqual(self.basket.state, 'new')
        self.assertEqual(self.basket.contact, self.contact)
        self.assertEqual(len(mail.outbox), 2)
        subjects = {message.subject for message in mail.outbox}
        self.assertIn(f'Заказ №{self.basket.pk} принят', subjects)
        self.assertIn(f'Накладная по заказу №{self.basket.pk}', subjects)

    def test_confirm_order_requires_foreign_contact(self):
        other_user = create_buyer('other@example.com')
        foreign_contact = create_contact(other_user)

        response = self.client.post(
            '/api/v1/order',
            {'id': self.basket.id, 'contact': foreign_contact.id},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.basket.refresh_from_db()
        self.assertEqual(self.basket.state, 'basket')

    def test_order_list_and_detail(self):
        self.client.post(
            '/api/v1/order',
            {'id': self.basket.id, 'contact': self.contact.id},
            format='json',
        )

        response = self.client.get('/api/v1/order')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['total_sum'], 2000)

        response = self.client.get(f'/api/v1/order/{self.basket.id}')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['state'], 'new')

    def test_staff_changes_status_and_client_is_notified(self):
        self.client.post(
            '/api/v1/order',
            {'id': self.basket.id, 'contact': self.contact.id},
            format='json',
        )
        staff = User.objects.create_user(
            email='staff@example.com',
            password='BanaNa-2026-x',
            is_staff=True,
            is_active=True,
        )
        client = APIClient()
        client.force_authenticate(staff)
        mail.outbox.clear()

        response = client.patch(
            f'/api/v1/order/{self.basket.id}',
            {'state': 'assembled'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.basket.refresh_from_db()
        self.assertEqual(self.basket.state, 'assembled')
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Статус заказа', mail.outbox[0].subject)

    def test_buyer_cannot_change_status(self):
        self.client.post(
            '/api/v1/order',
            {'id': self.basket.id, 'contact': self.contact.id},
            format='json',
        )
        response = self.client.patch(
            f'/api/v1/order/{self.basket.id}',
            {'state': 'sent'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class ContactApiTests(TestCase):
    def setUp(self):
        self.buyer = create_buyer()
        self.client = APIClient()
        self.client.force_authenticate(self.buyer)

    def test_contact_crud(self):
        response = self.client.post(
            '/api/v1/user/contact',
            {'city': 'Москва', 'street': 'Ленина', 'phone': '+79991112233'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        contact_id = response.data['id']

        response = self.client.get('/api/v1/user/contact')
        self.assertEqual(len(response.data), 1)

        response = self.client.put(
            '/api/v1/user/contact',
            {'id': contact_id, 'house': '7'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        response = self.client.delete(
            '/api/v1/user/contact',
            {'items': str(contact_id)},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
