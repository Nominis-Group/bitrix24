#!/usr/bin/env python3
"""
Утилита для миграции данных между базами MariaDB с разным структурой полей.
"""

import pymysql
from typing import List, Dict, Any, Callable

# КОНФИГУРАЦИЯ
SOURCE_CONFIG = {
    'host': 'localhost',
    'user': 'root',
    'password': 'source_password',
    'database': 'source_db',
    'port': 3306,
    'charset': 'utf8mb4'
}

DEST_CONFIG = {
    'host': 'localhost',
    'user': 'root',
    'password': 'dest_password',
    'database': 'dest_db',
    'port': 3306,
    'charset': 'utf8mb4'
}

# НАСТРОЙКИ МИГРАЦИИ
# Описывает, как поля из исходной таблицы маппятся в целевую
# 'source_field': имя поля в исходной БД (или None, если поле генерируется)
# 'dest_field': имя поля в целевой БД
# 'transform': функция для преобразования значения (или None)
MAPPING_RULES = [
    {
        'source_field': 'id',
        'dest_field': 'id',
        'transform': None
    },
    {
        'source_field': 'user_name',      # Старое имя
        'dest_field': 'username',         # Новое имя
        'transform': lambda x: x.strip() if x else None  # Пример трансформации
    },
    {
        'source_field': 'email_address',
        'dest_field': 'email',
        'transform': None
    },
    {
        'source_field': None,             # Поле отсутствует в источнике
        'dest_field': 'created_at',       # Заполняем дефолтным значением
        'transform': lambda x: '2023-01-01 00:00:00' 
    }
]

SOURCE_TABLE = 'users_old'
DEST_TABLE = 'users_new'


def get_connection(config):
    """Создает подключение к базе данных."""
    try:
        return pymysql.connect(**config)
    except Exception as e:
        print(f"Ошибка подключения к БД: {e}")
        raise


def fetch_data(cursor, table: str, fields: List[str]) -> List[Dict[str, Any]]:
    """Извлекает данные из исходной таблицы."""
    # Фильтруем поля, которые реально есть в источнике (исключаем None)
    source_fields = [f['source_field'] for f in fields if f['source_field']]
    
    if not source_fields:
        return []

    columns = ', '.join([f"`{f}`" for f in source_fields])
    query = f"SELECT {columns} FROM `{table}`"
    
    print(f"Выполнение запроса: {query}")
    cursor.execute(query)
    
    columns = [desc[0] for desc in cursor.description]
    results = []
    for row in cursor.fetchall():
        results.append(dict(zip(columns, row)))
    
    return results


def transform_row(row: Dict[str, Any], rules: List[Dict]) -> Dict[str, Any]:
    """Преобразует строку данных согласно правилам маппинга."""
    new_row = {}
    for rule in rules:
        dest_field = rule['dest_field']
        source_field = rule['source_field']
        transform_func = rule['transform']
        
        value = None
        if source_field:
            value = row.get(source_field)
        
        if transform_func:
            value = transform_func(value)
            
        new_row[dest_field] = value
    
    return new_row


def insert_data(cursor, table: str, rows: List[Dict[str, Any]]):
    """Вставляет данные в целевую таблицу."""
    if not rows:
        return

    # Берем ключи из первой строки как список полей назначения
    fields = list(rows[0].keys())
    columns = ', '.join([f"`{f}`" for f in fields])
    placeholders = ', '.join(['%s'] * len(fields))
    
    query = f"INSERT INTO `{table}` ({columns}) VALUES ({placeholders})"
    
    values_list = []
    for row in rows:
        values_list.append(tuple(row[f] for f in fields))
    
    print(f"Вставка {len(values_list)} записей в {table}...")
    cursor.executemany(query, values_list)


def migrate():
    """Основная функция миграции."""
    print("Начало миграции...")
    
    source_conn = None
    dest_conn = None
    
    try:
        # Подключение к источнику
        source_conn = get_connection(SOURCE_CONFIG)
        source_cursor = source_conn.cursor(pymysql.cursors.DictCursor)
        
        # Подключение к назначению
        dest_conn = get_connection(DEST_CONFIG)
        dest_cursor = dest_conn.cursor()
        
        # 1. Извлечение данных
        raw_data = fetch_data(source_cursor, SOURCE_TABLE, MAPPING_RULES)
        print(f"Извлечено записей: {len(raw_data)}")
        
        if not raw_data:
            print("Нет данных для миграции.")
            return

        # 2. Трансформация данных
        transformed_data = [transform_row(row, MAPPING_RULES) for row in raw_data]
        
        # Опционально: Очистка целевой таблицы перед вставкой
        # dest_cursor.execute(f"TRUNCATE TABLE `{DEST_TABLE}`")
        # print("Целевая таблица очищена.")

        # 3. Вставка данных
        insert_data(dest_cursor, DEST_TABLE, transformed_data)
        
        # Фиксация транзакции
        dest_conn.commit()
        print("Миграция успешно завершена!")
        
    except Exception as e:
        print(f"Критическая ошибка: {e}")
        if dest_conn:
            dest_conn.rollback()
            print("Откат транзакции выполнен.")
    finally:
        if source_conn:
            source_conn.close()
        if dest_conn:
            dest_conn.close()


if __name__ == "__main__":
    migrate()
