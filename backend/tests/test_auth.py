"""Тесты регистрации, авторизации и восстановления пароля."""
from django.core import mail
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from backend.models import ConfirmEmailToken, User
from backend.tests.base import TEST_PASSWORD


class AuthApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_register_creates_inactive_user_and_sends_email(self):
        response = self.client.post(
            '/api/v1/user/register',
            {
                'first_name': 'Иван',
                'last_name': 'Иванов',
                'email': 'new@example.com',
                'password': TEST_PASSWORD,
                'company': 'ООО Ромашка',
                'position': 'Менеджер',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(email='new@example.com')
        self.assertFalse(user.is_active)
        self.assertTrue(ConfirmEmailToken.objects.filter(user=user).exists())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Подтверждение регистрации', mail.outbox[0].subject)

    def test_register_rejects_weak_password(self):
        response = self.client.post(
            '/api/v1/user/register',
            {
                'first_name': 'Иван',
                'last_name': 'Иванов',
                'email': 'weak@example.com',
                'password': '123',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_confirm_email_activates_user(self):
        self.client.post(
            '/api/v1/user/register',
            {
                'first_name': 'Иван',
                'last_name': 'Иванов',
                'email': 'confirm@example.com',
                'password': TEST_PASSWORD,
            },
            format='json',
        )
        token = ConfirmEmailToken.objects.get(user__email='confirm@example.com')

        response = self.client.post(
            '/api/v1/user/register/confirm',
            {'email': 'confirm@example.com', 'token': token.key},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(User.objects.get(email='confirm@example.com').is_active)

    def test_login_returns_token(self):
        self.client.post(
            '/api/v1/user/register',
            {
                'first_name': 'Иван',
                'last_name': 'Иванов',
                'email': 'login@example.com',
                'password': TEST_PASSWORD,
            },
            format='json',
        )
        token = ConfirmEmailToken.objects.get(user__email='login@example.com')
        self.client.post(
            '/api/v1/user/register/confirm',
            {'email': 'login@example.com', 'token': token.key},
            format='json',
        )

        response = self.client.post(
            '/api/v1/user/login',
            {'email': 'login@example.com', 'password': TEST_PASSWORD},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['Status'])
        self.assertTrue(response.data['Token'])

    def test_login_inactive_user_forbidden(self):
        User.objects.create_user(
            email='inactive@example.com', password=TEST_PASSWORD
        )
        response = self.client.post(
            '/api/v1/user/login',
            {'email': 'inactive@example.com', 'password': TEST_PASSWORD},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_password_reset_sends_email(self):
        User.objects.create_user(
            email='reset@example.com',
            password=TEST_PASSWORD,
            is_active=True,
        )
        response = self.client.post(
            '/api/v1/user/password_reset',
            {'email': 'reset@example.com'},
            format='json',
        )
        self.assertIn(
            response.status_code,
            (status.HTTP_200_OK, status.HTTP_201_CREATED),
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Сброс пароля', mail.outbox[0].subject)
