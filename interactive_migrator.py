#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import pymysql
import getpass
import sys
from typing import Dict, Any, Optional, List, Tuple

# ================= НАСТРОЙКИ ПОДКЛЮЧЕНИЯ =================

# Старая база данных (Источник)
OLD_DB_CONFIG = {
    'host': 'localhost',
    'port': 3306,
    'user': 'root',
    'password': '',  # Оставьте пустым, чтобы ввести пароль при запуске
    'database': 'old_project_db',
    'charset': 'utf8mb4'
}

# Новая база данных (Приемник)
NEW_DB_CONFIG = {
    'host': 'localhost',
    'port': 3306,
    'user': 'root',
    'password': '',  # Оставьте пустым, чтобы ввести пароль при запуске
    'database': 'new_project_db',
    'charset': 'utf8mb4'
}

# ================= НАСТРОЙКИ МИГРАЦИИ =================

# Имя таблицы в старой базе и в новой
SOURCE_TABLE = 'products'
DESTINATION_TABLE = 'products_new'

# Первичный ключ (для отображения прогресса и логики)
PRIMARY_KEY = 'id'

# Маппинг полей: {'новое_поле': 'старое_поле'}
# Если поле в новой базе не имеет аналога в старой, его не указываем здесь
# (оно будет запрошено вручную или установлено в NULL/Default, если не обязательное)
FIELD_MAPPING = {
    'name': 'title',          # new.name <- old.title
    'description': 'body',    # new.description <- old.body
    'price': 'cost',          # new.price <- old.cost
    'sku': 'article',         # new.sku <- old.article
    # 'category_id': 'cat_id', # Пример: если имена совпадают, можно просто скопировать ключ
}

# Поля в новой базе, которые не маппятся со старой, а должны быть заполнены дефолтом
# или вычислены. Если поле NOT NULL без дефолта, потребуется ручной ввод.
DEFAULT_VALUES = {
    'status': 'active',       # Новое поле, которое всегда 'active'
    'created_at': None        # Пусть БД сама поставит CURRENT_TIMESTAMP, если настроено
}

# ================= ЛОГИКА ПРОГРАММЫ =================

def get_connection(config: Dict) -> pymysql.Connection:
    if not config['password']:
        pwd = getpass.getpass(f"Введите пароль для БД '{config['database']}' ({config['user']}@{config['host']}): ")
        config['password'] = pwd
    
    try:
        return pymysql.connect(**config)
    except Exception as e:
        print(f"❌ Ошибка подключения к базе {config['database']}: {e}")
        sys.exit(1)

def fetch_source_data(cursor: pymysql.cursors.DictCursor) -> List[Dict]:
    """Получает все записи из исходной таблицы."""
    sql = f"SELECT * FROM {SOURCE_TABLE}"
    cursor.execute(sql)
    return cursor.fetchall()

def transform_record(old_record: Dict) -> Tuple[Dict, Dict]:
    """
    Преобразует старую запись в формат новой.
    Возвращает кортеж: (новыйсловарь_данных, словарь_проблемных_полей)
    """
    new_record = {}
    manual_fields_needed = []

    # 1. Применяем маппинг
    for new_field, old_field in FIELD_MAPPING.items():
        if old_field in old_record:
            new_record[new_field] = old_record[old_field]
        else:
            print(f"⚠️ Предупреждение: Поле '{old_field}' не найдено в старой записи для маппинга в '{new_field}'")
            new_record[new_field] = None

    # 2. Добавляем дефолтные значения
    for field, value in DEFAULT_VALUES.items():
        new_record[field] = value

    # 3. Определяем, какие поля остались незаполненными (критичные)
    # Для этого нам нужно знать структуру новой таблицы, но пока сделаем эвристику:
    # Если поле есть в новой таблице (мы узнаем это при первой попытке или заранее), 
    # но его нет в new_record, помечаем как требующее ввода.
    
    # В этой версии мы будем запрашивать ввод только если пользователь выберет режим 'm' (manual)
    # или если при вставке возникнет ошибка (обработаем позже).
    
    return new_record, {}

def print_record_comparison(old_rec: Dict, new_rec: Dict):
    """Красиво выводит сравнение полей."""
    print("\n" + "="*50)
    print(f"📦 ЗАПИСЬ #{old_rec.get(PRIMARY_KEY)}")
    print("="*50)
    
    print("\n🔵 СТАРАЯ БАЗА (Источник):")
    for k, v in old_rec.items():
        print(f"   {k}: {v}")

    print("\n🟢 НОВАЯ БАЗА (Будет вставлено):")
    for k, v in new_rec.items():
        print(f"   {k}: {v}")
    
    print("-" * 50)

def get_user_choice() -> str:
    print("\nДействия:")
    print("  [Enter] -> Экспортировать запись")
    print("  [m]     -> Ручное редактирование полей перед экспортом")
    print("  [s]     -> Пропустить запись")
    print("  [q]     -> Выход")
    
    choice = input("\nВаш выбор: ").strip().lower()
    if choice == '':
        return 'y'
    return choice

def manual_edit_record(new_rec: Dict) -> Dict:
    """Позволяет пользователю изменить значения полей."""
    print("\n✏️  РЕЖИМ РУЧНОГО РЕДАКТИРОВАНИЯ")
    print("Введите новое значение для поля или нажмите Enter, чтобы оставить текущее.")
    
    edited_rec = new_rec.copy()
    for field, current_val in new_rec.items():
        user_input = input(f"  {field} [{current_val}]: ").strip()
        if user_input:
            # Пытаемся сохранить тип данных (если было число, пробуем привести к числу)
            if isinstance(current_val, int):
                try:
                    edited_rec[field] = int(user_input)
                except ValueError:
                    edited_rec[field] = user_input
            elif isinstance(current_val, float):
                try:
                    edited_rec[field] = float(user_input)
                except ValueError:
                    edited_rec[field] = user_input
            else:
                edited_rec[field] = user_input
                
    return edited_rec

def insert_record(cursor: pymysql.cursors.DictCursor, table: str, data: Dict):
    """Вставляет запись в новую базу."""
    if not data:
        return False
        
    fields = list(data.keys())
    values = list(data.values())
    
    placeholders = ', '.join(['%s'] * len(fields))
    columns = ', '.join([f"`{f}`" for f in fields])
    
    sql = f"INSERT INTO {table} ({columns}) VALUES ({placeholders})"
    
    try:
        cursor.execute(sql, values)
        return True
    except Exception as e:
        print(f"❌ Ошибка вставки: {e}")
        return False

def main():
    print("🚀 Запуск интерактивного миграционера баз данных")
    
    # Подключение
    conn_old = get_connection(OLD_DB_CONFIG)
    conn_new = get_connection(NEW_DB_CONFIG)
    
    try:
        cursor_old = conn_old.cursor(pymysql.cursors.DictCursor)
        cursor_new = conn_new.cursor()
        
        records = fetch_source_data(cursor_old)
        total = len(records)
        print(f"\nНайдено записей для миграции: {total}")
        
        migrated_count = 0
        skipped_count = 0
        
        for i, old_rec in enumerate(records):
            print(f"\n>>> Обработка записи {i+1}/{total}")
            
            # Трансформация
            new_rec, _ = transform_record(old_rec)
            
            # Отображение
            print_record_comparison(old_rec, new_rec)
            
            # Выбор пользователя
            while True:
                choice = get_user_choice()
                
                if choice == 'q':
                    print("\n🛑 Работа прервана пользователем.")
                    return
                
                elif choice == 's':
                    print("⏭️ Запись пропущена.")
                    skipped_count += 1
                    break
                
                elif choice == 'm':
                    new_rec = manual_edit_record(new_rec)
                    print("\nОбновленные данные для вставки:")
                    for k, v in new_rec.items():
                        print(f"   {k}: {v}")
                    # После редактирования спрашиваем снова, подтверждает ли пользователь
                    confirm = input("\nВставить эти данные? [Enter]/n: ").strip().lower()
                    if confirm == 'n':
                        continue # Вернуться к выбору действия
                    # Иначе идем на вставку
                    
                # Вставка (по умолчанию 'y' или после подтверждения 'm')
                if choice in ['y', 'm'] or (choice == '' and 'y'): 
                    # Небольшая логическая поправка: если мы попали сюда после 'm' и подтверждения,
                    # то цикл while должен прерваться. 
                    # Упростим: если выбор 'y' или (пустой и не были в режиме ожидания после 'm')
                    
                    # Реализуем вставку сразу, если это не отмена
                    if choice != 's' and choice != 'q':
                         success = insert_record(cursor_new, DESTINATION_TABLE, new_rec)
                         if success:
                             conn_new.commit()
                             print("✅ Запись успешно добавлена!")
                             migrated_count += 1
                         else:
                             conn_new.rollback()
                             print("⚠️ Запись не добавлена из-за ошибки.")
                         break
            
        print("\n" + "="*50)
        print("🎉 Миграция завершена!")
        print(f"Успешно перенесено: {migrated_count}")
        print(f"Пропущено: {skipped_count}")
        print("="*50)

    finally:
        conn_old.close()
        conn_new.close()

if __name__ == "__main__":
    main()
