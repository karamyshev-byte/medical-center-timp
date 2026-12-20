"""Проверка формата номера при регистрации."""
import re
import phonenumbers

PHONE_ERROR = ('Неверный формат номера. Введите российский номер из 11 цифр. '
               'В начале укажите +7, 7 или 8, затем только цифры без пробелов, '
               'скобок и дефисов. Пример для России — +79001234567.')


def normalize_ru_phone(raw):
    value = raw.strip()
    if not re.fullmatch(r'(?:[+]7|7|8)[0-9]{10}', value):
        return None
    number = '7' + value[-10:]
    parsed = phonenumbers.parse('+' + number, None)
    if phonenumbers.is_valid_number_for_region(parsed, 'RU'):
        return number
    return None
